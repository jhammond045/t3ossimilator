"""Makes the plan, runs it, and undoes it."""
import hashlib
import json
import os
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from t3ossimilator import __version__, slim
from t3ossimilator.actions import (KEEP, OFFLINE_TRIGGERS, OK, TODO, TRIGGERS, WAIT, Action, Context, File, Install, State, Unit, undo)
from t3ossimilator.config import PATH as CONFIG_PATH
from t3ossimilator.config import Config, render
from t3ossimilator.distros import Distro, detect
from t3ossimilator.facts import gather
from t3ossimilator.journal import History, Run
from t3ossimilator.modules import MODULES, RISKS, Build, own, selected
from t3ossimilator.packages import BACKENDS
from t3ossimilator.resources import lock
from t3ossimilator.target import Problem, Target

PROGRAM = "/usr/local/bin/t3ossimilator"
GUARDED = ("ssh-keys-only", "firewall")  # a mistake here can lock the owner out
GUARD_UNIT = "t3ossimilator-guard"


@dataclass
class Step:
    module: str
    action: Action
    state: State
    risks: list = field(default_factory=list)  # that the owner has not accepted

    @property
    def go(self) -> bool:
        return self.state.status == TODO and not self.risks

    def json(self, ctx: Context) -> dict:
        return {"module": self.module, "id": self.action.id, "kind": self.action.kind, "what": self.action.describe(), "status": self.state.status,
                "detail": self.state.detail, "needs_approval": self.risks, "restart": self.action.restart}


@dataclass
class Plan:
    steps: list
    notes: list
    missing_removals: list  # packages that slimming would remove and nobody approved

    @property
    def todo(self) -> list:
        return [s for s in self.steps if s.go]

    @property
    def waiting(self) -> list:
        """Steps that need an approval."""
        return [s for s in self.steps if s.state.status == TODO and s.risks]


class Engine:
    def __init__(self, target: Target, config: Config, reset: bool = False, save_config: bool = False) -> None:
        self.target, self.config, self.save_config = target, config, save_config
        self.distro: Distro = detect(target)
        self.facts = gather(target)
        self.history = History(target)
        config.check(MODULES, RISKS)
        if self.facts["is_t3os"]:
            raise Problem("this PC already runs t3os. Use `t3os update` there. t3ossimilator is for other systems")
        managed, units = {}, set()
        if target.exists("/var/lib/t3ossimilator/runs"):
            try:
                managed = self.history.managed()
                units = {n for r in self.history.active() if r["kind"] == "unit" and r["want"] == "enabled" for n in r["units"]}
            except Problem:
                pass  # `plan` without root: everything that is installed still compares equal
        self.ctx = Context(target, BACKENDS[self.distro.family](target), managed, units, reset)
        users = target.users()
        if not users:
            raise Problem("this system has no normal user account. Create one first: agents must not run as root")
        if not config.user:
            if len(users) > 1:
                raise Problem(f"this system has several users ({', '.join(u.name for u in users)}). Name the one for agents: --user NAME")
            config.user = users[0].name
        self.user = target.user(config.user)

    # ---------------------------------------------------------------- plan
    def build(self) -> Build:
        return Build(self.target, self.distro, self.config, self.user, self.ctx, self.facts)

    def own_steps(self) -> list[Action]:
        """This program, its config and, after the live USB, the service that finishes the work."""
        out: list[Action] = []
        here = Path(sys.argv[0]).resolve()
        if zipfile.is_zipfile(here) and str(here) != "/usr/bin/t3ossimilator" and not self.target.exists("/usr/bin/t3ossimilator"):
            out.append(File(id="program", path=PROGRAM, content=here.read_bytes(), mode=0o755, why="So that you can undo, check and repeat this"))
        if self.save_config:
            out.append(File(id="config", path=CONFIG_PATH, content=render(self.config).encode()))
        if self.target.offline:
            out += [own("systemd/t3ossimilator-resume.service", "/etc/systemd/system/t3ossimilator-resume.service",
                        why="Finishes at the next start what needs the running system"),
                    Unit(id="resume", names=["t3ossimilator-resume.service"])]
        return out

    def plan(self) -> Plan:
        build, seen, steps = self.build(), set(), []
        notes = list(self.distro.notes)
        approved = set(self.config.approve)
        self.ctx.pending_sources = False
        wanted: set[str] = set()
        for name, actions, risks in [("t3ossimilator", self.own_steps(), frozenset()),
                                     *((m, MODULES[m].build(build), MODULES[m].risks) for m in selected(self.config))]:
            for action in actions:
                key = (action.kind, getattr(action, "path", "") or getattr(action, "do", "") or action.describe(), str(getattr(action, "names", "")), action.id if action.kind == "unit" else "")
                if key in seen:
                    continue
                seen.add(key)
                if isinstance(action, Install):
                    wanted |= set(action.names)
                # Arch Linux has these packages in its own repositories.
                needs = set(risks | action.risks) - ({"vendor-repos"} if self.distro.family != "apt" else set())
                state = action.check(self.ctx)
                steps.append(Step(name, action, state, sorted(needs - approved)))
                if state.status == TODO and "packages" in action.after and not needs - approved:
                    self.ctx.pending_sources = True
        if self.facts["firewall"] and "firewall" in selected(self.config):
            notes.append(f"{self.facts['firewall']} already protects this PC, so the firewall of t3os stays out.")
        slimming, missing = slim.build(self.ctx, self.distro, self.facts, self.config, wanted)
        for action in slimming:
            risks = ["slim.approve_removals"] if action.kind == "remove" and missing else []
            steps.append(Step("slim", action, action.check(self.ctx), risks))
        need = max(3.0, 6.0 if "dev-tools" in selected(self.config) else 3.0)
        if self.facts["free_gib"] < need and any(s.go for s in steps):
            notes.append(f"Only {self.facts['free_gib']} GiB are free. The chosen modules can need {need:.0f} GiB.")
        return Plan(steps, notes, missing)

    def digest(self, plan: Plan) -> str:
        """Changes when anything that would be done changes."""
        parts = [[s.module, s.action.id, s.action.describe(), s.state.status, s.risks, s.action.preview(self.ctx)] for s in plan.steps if s.state.status == TODO]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    def json(self, plan: Plan) -> dict:
        return {"t3ossimilator": __version__, "t3os": lock()["version"], "distro": self.distro.id, "version": self.distro.version, "user": self.user.name,
                "modules": selected(self.config), "approved": self.config.approve, "digest": self.digest(plan), "notes": plan.notes,
                "removals_to_approve": plan.missing_removals, "steps": [s.json(self.ctx) for s in plan.steps], "facts": self.facts}

    # ---------------------------------------------------------------- apply
    def apply(self, plan: Plan, say, guard_seconds: int = 300, snapshot: bool = True) -> "tuple[Run | None, list[str]]":
        """Runs the plan. Returns the run and what failed."""
        if not plan.todo:
            return None, []
        if os.geteuid() != 0:
            raise Problem("changes need root: sudo t3ossimilator apply")
        run = self.history.start(self.json(plan), self.ctx.packages.installed())
        if snapshot and self.facts["snapper"] and not self.target.offline:
            result = self.target.run("snapper", "-c", "root", "create", "--print-number", "-c", "number", "-d", f"before t3ossimilator {run.id}", timeout=120)
            run.append({"event": "snapshot", "number": result.out.strip(), "error": result.err.strip()})
            say(f"snapshot {result.out.strip()} of / made with snapper" if result.ok else f"no snapshot: {result.err.strip()}")
        failed: list[str] = []
        pending: list[str] = []
        guarded = False
        steps = plan.todo
        for index, step in enumerate(steps):
            action = step.action
            # A step before this one can have changed the answer, for example a new package source.
            self.ctx.pending_sources = False
            state = action.check(self.ctx)
            if state.status != TODO:
                say(f"{step.module}: {action.id}: {state.detail or 'already done'}")
            else:
                if step.module in GUARDED and not self.target.offline and guard_seconds and not guarded:
                    self.start_guard(run, guard_seconds)
                    guarded = True
                say(f"{step.module}: {action.describe()[:100]}")
                record = {"n": index, "module": step.module, "id": action.id, "kind": action.kind}
                try:
                    record.update(action.begin(self.ctx, run))
                    run.append({"event": "begin", **record})
                    after = action.apply(self.ctx, run)
                    run.append({"event": "end", "n": index, "after": after})
                    pending += [t for t in action.after if t not in pending]
                except (Problem, OSError) as problem:
                    failed.append(f"{step.module}: {problem}")
                    say(f"FAILED {step.module}: {problem}")
                    if action.kind == "file" and "path" in record:  # never leave a file that was refused
                        undo(self.ctx, run, {**record, "done": False}, set(), force=True)
                        run.append({"event": "undone", "n": index})
                        pending = [t for t in pending if t not in action.after]
                    if not getattr(action, "optional", False):
                        say("Stopped. Run the same command again after you fixed the cause, or undo this run with "
                            f"`sudo t3ossimilator rollback {run.id}`.")
                        break
            # Triggers run once for each module, and before its next package step.
            following = steps[index + 1] if index + 1 < len(steps) else None
            if pending and (following is None or following.module != step.module or following.action.kind not in ("file", "link") or "packages" in pending):
                self.trigger(pending, failed, say)
                pending = []
        if pending:
            self.trigger(pending, failed, say)
        if not self.target.offline and any(r["kind"] == "file" and r["path"].startswith("/etc/systemd/") for r in run.records()):
            TRIGGERS["systemd"](self.ctx)
        run.append({"event": "finished", "failed": failed})
        return run, failed

    def trigger(self, names: list, failed: list, say) -> None:
        for name in names:
            if self.target.offline and name not in OFFLINE_TRIGGERS:
                continue
            try:
                TRIGGERS[name](self.ctx)
            except Problem as problem:
                failed.append(f"reload {name}: {problem}")
                say(f"FAILED reload {name}: {problem}")

    def start_guard(self, run: Run, seconds: int) -> None:
        program = PROGRAM if self.target.exists(PROGRAM) else str(Path(sys.argv[0]).resolve())
        self.target.run("systemctl", "stop", f"{GUARD_UNIT}.timer", f"{GUARD_UNIT}.service")
        self.target.run("systemd-run", f"--unit={GUARD_UNIT}", f"--on-active={seconds}", "--collect", f"--description=Undo {run.id} unless the owner confirms",
                        program, "rollback", run.id, "--only", ",".join(GUARDED), "--yes", check=True)
        run.append({"event": "guard", "seconds": seconds})

    # ---------------------------------------------------------------- rollback
    def rollback(self, runs: list, only: "set[str]", say, force: bool = False) -> tuple[list[str], list[str]]:
        """Undoes runs, the newest change first. Returns what was left, and what failed."""
        if os.geteuid() != 0:
            raise Problem("changes need root: sudo t3ossimilator rollback")
        # Not every protected name: the PC worked without what the run added. Only what somebody uses now.
        keep = set(slim.in_use(self.ctx)) | self.ctx.packages.essential()
        left, failed, waiting = [], [], []
        for run in sorted(runs, key=lambda r: r.id, reverse=True):
            for record in reversed(run.records()):
                if record["undone"] or (only and record["module"] not in only):
                    continue
                what = record.get("path") or " ".join(record.get("units", [])) or record["id"]
                if self.target.offline and record["kind"] == "command" and record["undo"]:
                    waiting.append(record["id"])
                    continue
                if waiting and record["module"] == "t3ossimilator" and record["id"] == "program":
                    continue  # the running system needs it for the rest
                say(f"undo {record['module']}: {record['kind']} {what}")
                try:
                    note = undo(self.ctx, run, record, keep, force)
                except (Problem, OSError) as problem:
                    failed.append(f"{record['module']}: {problem}")
                    say(f"FAILED {problem}")
                    continue
                if note:
                    left.append(f"{record['module']}: {note}")
                    say(f"  {note}")
                run.append({"event": "undone", "n": record["n"], "after": {"note": note}})
        if waiting:
            left.append(f"{', '.join(waiting)}: only the running system can undo this. Start it, and run `sudo t3ossimilator rollback --all` there")
        if not self.target.offline:
            for name in ("systemd", "sysctl", "logind"):
                TRIGGERS[name](self.ctx)
            if not only or "ssh-keys-only" in only:
                TRIGGERS["sshd"](self.ctx)
        return left, failed


__all__ = ["Engine", "Plan", "Step", "KEEP", "OK", "TODO", "WAIT", "GUARD_UNIT", "GUARDED"]
