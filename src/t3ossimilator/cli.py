"""t3ossimilator: bring the benefits of t3os to the Linux that is already installed.

  sudo t3ossimilator                 guided: questions, a preview, then the changes
  t3ossimilator plan                 what would change. Changes nothing
  sudo t3ossimilator apply           make this PC what the config says. Run it again any time
  sudo t3ossimilator verify          check that everything is there and works
  sudo t3ossimilator rollback        undo the last run
"""
import argparse
import json
import os
import sys
from pathlib import Path

from t3ossimilator import __version__, guided, slim, ui
from t3ossimilator.config import PATH, PRESETS, Config, parse, render
from t3ossimilator.distros import detect
from t3ossimilator.facts import gather
from t3ossimilator.journal import History
from t3ossimilator.modules import MODULES, RISKS, selected
from t3ossimilator.planner import GUARD_UNIT, Engine, Plan
from t3ossimilator.resources import data, lock
from t3ossimilator.target import Problem, Target, who_runs_this

DONE, ERROR, CHANGES, APPROVAL, UNHEALTHY = 0, 1, 2, 3, 4


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="t3ossimilator", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog="Exit codes: 0 done, 1 error, 2 changes are pending (plan), 3 something needs your approval, 4 a check failed (verify).")
    p.add_argument("--version", action="version", version=f"t3ossimilator {__version__}, from t3os {lock()['version']}")
    p.add_argument("--root", default="/", help="an installed system that is mounted here, instead of this PC")
    p.add_argument("--verbose", "-v", action="store_true", help="show each command")
    sub = p.add_subparsers(dest="command", metavar="COMMAND")

    def command(name: str, text: str, config: bool = False) -> argparse.ArgumentParser:
        c = sub.add_parser(name, help=text, description=text)
        if config:
            c.add_argument("--config", metavar="FILE", help=f"default: {PATH}, when it is there")
            c.add_argument("--user", help="the account that agents run as")
            c.add_argument("--preset", choices=PRESETS)
            c.add_argument("--enable", action="append", default=[], metavar="MODULE", help="again for more")
            c.add_argument("--disable", action="append", default=[], metavar="MODULE")
            c.add_argument("--approve", action="append", default=[], metavar="RISK", help="accept a risk. `modules` lists them")
            c.add_argument("--slim", action="append", default=[], metavar="ID", help="a candidate of `slim`, or a package")
            c.add_argument("--approve-removals", default="", metavar="A,B", help="every package that may go, by name")
        return c

    def output(c, *names: str) -> None:
        for name in names:
            c.add_argument(f"--{name}", action="store_true", help={"json": "for programs", "diff": "show what changes in each file"}[name])

    command("guided", "Questions, a preview, then the changes")
    c = command("plan", "Shows what would change. Changes nothing", True)
    output(c, "json", "diff")
    c.add_argument("--out", metavar="FILE", help="save the plan, for `apply --plan FILE`")
    c.add_argument("--reset-drift", action="store_true", help="also replace what somebody changed after an earlier run")
    c = command("apply", "Makes this PC what the config says", True)
    output(c, "json", "diff")
    c.add_argument("--yes", "-y", action="store_true", help="do not ask. It accepts no risk: use --approve for that")
    c.add_argument("--dry-run", action="store_true", help="the same as `plan`")
    c.add_argument("--plan", metavar="FILE", help="stop if the changes are not the ones in this file")
    c.add_argument("--reset-drift", action="store_true", help="also replace what somebody changed after an earlier run")
    c.add_argument("--guard", type=int, default=300, metavar="SECONDS", help="time to confirm SSH and firewall changes. 0 turns this off")
    c.add_argument("--no-snapshot", action="store_true", help="no snapper snapshot before the changes")
    c.add_argument("--no-save-config", action="store_true", help=f"do not write {PATH}")
    c.add_argument("--resume", action="store_true", help=argparse.SUPPRESS)
    output(command("verify", "Checks that everything is there and works", True), "json")
    output(command("status", "Shows the earlier runs and the config"), "json")
    c = command("rollback", "Undoes a run. Keeps what was changed after it")
    c.add_argument("run", nargs="?", help="default: the last one")
    c.add_argument("--all", action="store_true", help="every run: removes everything of t3ossimilator")
    c.add_argument("--only", default="", metavar="MODULE,MODULE", help="undo only these modules")
    c.add_argument("--force", action="store_true", help="also files that were changed after the run")
    c.add_argument("--yes", "-y", action="store_true")
    command("confirm", "Keeps the new SSH and firewall settings. Run it from a new connection")
    output(command("slim", "Lists packages and services that this PC may not need. Removes nothing", True), "json")
    output(command("modules", "Explains the modules and the risks"), "json")
    output(command("detect", "Shows what this program knows about this PC"), "json")
    output(command("parity", "Shows which parts of t3os there are for each distribution"), "json")
    c = command("init-config", "Prints a config to start from", True)
    c = command("live", "For the live USB: find an installed system and refit it")
    output(c, "json")
    c.add_argument("--list", action="store_true", help="only list the installed systems")
    c.add_argument("--system", metavar="ID", help="the system to change, from --list --json. Without it, the wizard asks")
    c.add_argument("--confirm", default="", metavar="HOSTNAME", help="the host name of that system, to be sure")
    c.add_argument("--do", choices=("plan", "apply", "rollback", "status"), default="plan")
    c.add_argument("--unlock-with", metavar="FILE", help="a file with the passphrase of the encrypted disks")
    c.add_argument("--yes", "-y", action="store_true")
    c.add_argument("--not-live", action="store_true", help=argparse.SUPPRESS)
    c.add_argument("rest", nargs=argparse.REMAINDER, help="more options for --do, after `--`")
    return p


def load_config(target: Target, args) -> "tuple[Config, bool]":
    """The config with the changes of the command line, and whether that is new."""
    path = getattr(args, "config", None)
    if path:
        try:
            text = Path(path).read_text()
        except OSError as error:
            raise Problem(f"{path}: {error.strerror}") from None
        config, new = parse(text, path), os.path.realpath(path) != PATH or target.offline
    elif target.exists(PATH):
        config, new = parse(target.text(PATH)), False
    else:
        config, new = Config(), True
    before = render(config)
    config.user = getattr(args, "user", None) or config.user
    if getattr(args, "preset", None):
        config.preset = args.preset
    for name in getattr(args, "enable", []):
        if name not in selected(config):
            guided.toggle(config, name, False) if name in MODULES else config.enable.append(name)
    for name in getattr(args, "disable", []):
        if name in selected(config):
            guided.toggle(config, name, True)
        elif name not in MODULES:
            config.disable.append(name)
    config.approve = list(dict.fromkeys(config.approve + getattr(args, "approve", [])))
    config.slim = list(dict.fromkeys(config.slim + getattr(args, "slim", [])))
    removals = [n for n in getattr(args, "approve_removals", "").replace(",", " ").split() if n]
    config.approve_removals = list(dict.fromkeys(config.approve_removals + removals))
    if not config.user and who_runs_this() in [u.name for u in target.users()] and not target.offline:
        config.user = who_runs_this()
    return config, new or render(config) != before


def show(engine: Engine, plan: Plan, diff: bool = False) -> None:
    ui.title(f"{engine.distro.name} {engine.distro.version} on {engine.facts['hostname']}, for {engine.user.name}")
    for note in plan.notes:
        print(ui.paint(ui.wrap(f"Note: {note}", "  "), "yellow"))
    for name in dict.fromkeys(s.module for s in plan.steps):
        steps = [s for s in plan.steps if s.module == name]
        rest = [s for s in steps if s.state.status != "ok" or s.state.detail]
        heading = MODULES[name].title if name in MODULES else {"slim": "Slimming"}.get(name, "This program")
        if not rest:
            print(f"{ui.mark('ok')} {heading}")
            continue
        print(f"\n{ui.paint(heading, 'bold')}")
        new = [s for s in rest if s.state.detail == "new file" and not s.action.why]
        if len(new) > 3 and not diff:  # --diff shows each one
            rest = [s for s in rest if s not in new]
            print(f"  {ui.mark('ask' if new[0].risks else 'change')} {len(new)} new files, such as {new[0].action.describe()}")
            if new[0].risks:
                print(f"           needs: {', '.join(new[0].risks)}")
        for s in rest:
            status = "ask" if s.state.status == "change" and s.risks else s.state.status
            line = f"{ui.mark(status)} {s.action.describe() if len(s.action.describe()) < 90 else s.action.describe()[:87] + '...'}"
            print(f"  {line}" + (ui.paint(f"  {s.state.detail}", "gray") if s.state.detail else ""))
            if s.risks:
                print(f"           needs: {', '.join(s.risks)}")
            if s.action.why:
                print(ui.paint(f"           {s.action.why}", "gray"))
            if s.state.status == "change" and (diff or s.action.kind == "remove" or (diff and s.action.kind == "command")):
                for text in s.action.preview(engine.ctx):
                    print(f"           {text}")
    todo, risks = plan.todo, sorted({r for s in plan.waiting for r in s.risks})
    print(f"\n{len(todo)} changes." if todo else "\nNothing to change.")
    for risk in risks:
        if risk in RISKS:
            print(ui.wrap(f"Left out until you accept it with `--approve {risk}`: {RISKS[risk]}", "  "))
    if plan.missing_removals:
        print(ui.wrap("Left out until you approve each package: --approve-removals " + ",".join(plan.missing_removals), "  "))


def run_apply(engine: Engine, plan: Plan, args) -> int:
    def say(text: str) -> None:
        print(f"  {text}", flush=True, file=sys.stderr if getattr(args, "json", False) else sys.stdout)
    run, failed = engine.apply(plan, say, getattr(args, "guard", 300), not getattr(args, "no_snapshot", False))
    if run:
        ui.title("Done." if not failed else f"{len(failed)} steps failed. The rest is done.")
        for text in failed:
            print(ui.wrap(text, "  "))
        print(f"  Undo:    sudo t3ossimilator rollback {run.id}\n  Check:   sudo t3ossimilator verify\n  Records: {run.folder}")
        if any(s.action.restart for s in plan.todo):
            print("  Restart the PC when it suits you. Some changes count only after that.")
        if any(event["event"] == "guard" for event in _events(run)):
            print(ui.paint(f"\n  SSH or the firewall changed. Open a NEW connection to this PC and run `sudo t3ossimilator confirm` there.\n"
                           f"  Without it, the old settings come back after {args.guard // 60} minutes.", "yellow"))
    if failed:
        return ERROR
    return APPROVAL if plan.waiting else DONE


def _events(run) -> list:
    from t3ossimilator.journal import read_lines
    return read_lines(run.folder / "journal.jsonl")


def cmd_plan(target: Target, args) -> int:
    config, new = load_config(target, args)
    engine = Engine(target, config, reset=args.reset_drift, save_config=new and not getattr(args, "no_save_config", False))
    if engine.distro.family == "apt" and not target.glob("/var/lib/apt/lists/*Packages*"):
        engine.distro.notes.append("The package lists are empty, so this plan is not complete. Run `sudo apt-get update` first.")
    plan = engine.plan()
    if args.json:
        print(json.dumps(engine.json(plan), indent=1))
    else:
        show(engine, plan, args.diff)
    if getattr(args, "out", None):
        Path(args.out).write_text(json.dumps(engine.json(plan), indent=1))
    return CHANGES if plan.todo else APPROVAL if plan.waiting else DONE


def cmd_apply(target: Target, args) -> int:
    if args.dry_run:
        return cmd_plan(target, args)
    if os.geteuid() != 0:
        raise Problem("changes need root: sudo t3ossimilator apply. Without root, use `t3ossimilator plan`")
    config, new = load_config(target, args)
    engine = Engine(target, config, reset=args.reset_drift, save_config=new and not args.no_save_config)
    with locked(target):
        engine.ctx.packages.refresh()
        plan = engine.plan()
        if args.plan:
            wanted = json.loads(Path(args.plan).read_text())["digest"]
            if engine.digest(plan) != wanted:
                show(engine, plan, args.diff)
                raise Problem(f"the changes are no longer the ones in {args.plan}. Nothing was done. Look at the plan above, and make a new one")
        if not args.json:
            show(engine, plan, args.diff)
        if plan.todo and not args.yes and not ui.yes("\nMake these changes?"):
            print("Nothing was changed.")
            return ERROR
        code = run_apply(engine, plan, args)
        if args.resume and code != ERROR:
            target.run("systemctl", "disable", "t3ossimilator-resume.service")
        if args.json:
            print(json.dumps({"code": code, **engine.json(engine.plan())}, indent=1))
    return code


def locked(target: Target):
    """Two runs at once would mix their records."""
    import fcntl
    path = target.path("/run/t3ossimilator.lock") if not target.offline else Path("/run/t3ossimilator.lock")
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Problem("another t3ossimilator runs now") from None
    return handle


def cmd_guided(target: Target, args) -> int:
    if os.geteuid() != 0:
        raise Problem("the guided mode changes the PC, so it needs root: sudo t3ossimilator. To only look: t3ossimilator plan")
    if not sys.stdin.isatty():
        raise Problem("the guided mode needs a terminal. For scripts: t3ossimilator apply --config FILE --yes")
    with locked(target):
        config = load_config(target, args)[0]
        print("Updating the package lists...")
        detect_backend(target).refresh()
        engine = guided.questions(target, config)
        plan = engine.plan()
        show(engine, plan)
        if not plan.todo:
            return DONE
        if ui.yes("\nShow each changed file?"):
            show(engine, plan, diff=True)
        if not ui.yes("\nMake these changes?"):
            print("Nothing was changed.")
            return DONE
        return run_apply(engine, plan, args)


def detect_backend(target: Target):
    from t3ossimilator.packages import BACKENDS
    return BACKENDS[detect(target).family](target)


def cmd_verify(target: Target, args) -> int:
    from t3ossimilator.verify import verify
    checks = verify(Engine(target, load_config(target, args)[0]))
    if args.json:
        print(json.dumps([vars(c) for c in checks], indent=1))
    else:
        for c in checks:
            print(f"{ui.mark(c.status)} {c.name}" + (ui.paint(f"  {c.detail}", "gray") if c.detail else ""))
    return UNHEALTHY if any(c.status == "fail" for c in checks) else DONE


def cmd_status(target: Target, args) -> int:
    runs = History(target).runs()
    rows = []
    for run in runs:
        records = run.records()
        rows.append({"id": run.id, "version": run.plan.get("t3ossimilator"), "changes": len(records), "undone": sum(r["undone"] for r in records),
                     "finished": run.finished, "modules": sorted({r["module"] for r in records})})
    if args.json:
        print(json.dumps({"version": __version__, "t3os": lock()["version"], "runs": rows}, indent=1))
        return DONE
    print(f"t3ossimilator {__version__}, from t3os {lock()['version']}")
    print(f"config: {PATH if target.exists(PATH) else 'none yet'}")
    for row in rows:
        state = "undone" if row["changes"] and row["undone"] == row["changes"] else "" if row["finished"] else "STOPPED IN THE MIDDLE. Run apply again, or roll it back"
        print(f"  {row['id']}  {row['changes']} changes in {', '.join(row['modules'])}  {state}")
    if not rows:
        print("  no runs yet")
    return DONE


def cmd_rollback(target: Target, args) -> int:
    history = History(target)
    only = {n for n in args.only.split(",") if n}
    if unknown := only - {*MODULES, "slim", "t3ossimilator"}:
        raise Problem(f"unknown module {', '.join(unknown)}")
    with locked(target):
        runs = history.runs() if args.all else [history.get(args.run)] if args.run else \
            [r for r in history.runs() if any(not x["undone"] for x in r.records())][-1:]
        changes = [x for r in runs for x in r.records() if not x["undone"] and (not only or x["module"] in only)]
        if not changes:
            print("Nothing to undo.")
            return DONE
        print(f"This undoes {len(changes)} changes of {', '.join(r.id for r in runs)}:")
        for x in changes:
            print(f"  {x['module']}: {x['kind']} {x.get('path') or ' '.join(x.get('units', x.get('added', x.get('removed', [])))) or x['id']}"[:160])
        if not args.yes and not ui.yes("Undo them?"):
            return ERROR
        config = Config(user=runs[-1].plan.get("user", ""), preset="none")
        left, failed = Engine(target, config).rollback(runs, only, lambda text: print(f"  {text}", flush=True), args.force)
    ui.title("Undone." if not failed else "Some of it failed.")
    for text in left + failed:
        print(ui.wrap(f"- {text}", "  "))
    print("  Restart the PC to end what still runs with the old settings.")
    return ERROR if failed else DONE


def cmd_confirm(target: Target, args) -> int:
    if os.geteuid() != 0:
        raise Problem("this needs root: sudo t3ossimilator confirm")
    if target.run("systemctl", "is-active", f"{GUARD_UNIT}.timer").out.strip() != "active":
        print("Nothing waits for a confirmation. If the time was over, the old settings are back: see `t3ossimilator status`.")
        return ERROR
    target.run("systemctl", "stop", f"{GUARD_UNIT}.timer", check=True)
    print("Confirmed. The new settings stay.")
    return DONE


def cmd_slim(target: Target, args) -> int:
    config, _ = load_config(target, args)
    config.slim, config.slim_services = [], []
    engine = Engine(target, config)
    wanted = {n for s in engine.plan().steps if s.action.kind == "install" for n in s.action.names}
    found, units = slim.candidates(engine.ctx, engine.distro, engine.facts, wanted), slim.services(engine.ctx, engine.facts)
    if args.json:
        print(json.dumps({"candidates": [vars(c) for c in found], "services": [vars(s) for s in units]}, indent=1))
        return DONE
    for c in found:
        print(f"\n{ui.paint(c.id, 'bold')}  {c.title}, {ui.size(c.size)}")
        print(ui.wrap(f"{c.why}.", "  "))
        print(ui.wrap("packages: " + " ".join(c.packages), "  "))
        if extra := [n for n in c.goes if n not in c.packages]:
            print(ui.paint(ui.wrap("depend on them and go too: " + " ".join(extra), "  "), "yellow"))
        for text in c.signs:
            print(ui.paint(f"  maybe in use: {text}", "yellow"))
        print(ui.wrap(f"stays: {c.blocked}", "  ") if c.blocked else
              f"  sudo t3ossimilator apply --slim {c.id} --approve-removals {','.join(c.goes)}")
    for s in units:
        print(f"\n{ui.paint(s.id, 'bold')}  service {' '.join(s.units)}: {s.why}" + (f" (maybe in use: {'; '.join(s.signs)})" if s.signs else ""))
    if not found and not units:
        print("Nothing found that this program knows.")
    return DONE


def cmd_modules(target: Target, args) -> int:
    if args.json:
        print(json.dumps({"modules": [{"id": m.id, "title": m.title, "gives": m.gives, "costs": m.costs, "presets": m.presets, "risks": sorted(m.risks)}
                                      for m in MODULES.values()], "risks": RISKS}, indent=1))
        return DONE
    for m in MODULES.values():
        print(f"\n{ui.paint(m.id, 'bold')}  {m.title}  ({'in ' + ', '.join(m.presets) if m.presets else 'only when you enable it'})")
        print(ui.wrap(f"{m.gives} {m.costs}".strip(), "  "))
        if m.risks:
            print(ui.paint(f"  needs approval: {', '.join(sorted(m.risks))}", "yellow"))
    ui.title("Risks, for --approve")
    for name, text in RISKS.items():
        print(ui.wrap(f"{name}: {text}", "  "))
    return DONE


def cmd_detect(target: Target, args) -> int:
    distro = detect(target)
    facts = {"distro": distro.id, "name": distro.name, "version": distro.version, "packages": distro.family, "tested": distro.tested,
             "users": [u.name for u in target.users()], **gather(target), "notes": distro.notes}
    print(json.dumps(facts, indent=1) if args.json else "\n".join(f"{k}: {v}" for k, v in facts.items()))
    return DONE


def cmd_parity(target: Target, args) -> int:
    table = data("parity.toml")
    if args.json:
        print(json.dumps(table, indent=1))
        return DONE
    names = list(table["distros"])
    print(f"{'':<34}" + "".join(f"{n:<10}" for n in names))
    for f in table["feature"]:
        print(f"{f['title'][:33]:<34}" + "".join(f"{f['status'].get(n, f['status'].get('all', '?')):<10}" for n in names))
    return DONE


def cmd_init_config(target: Target, args) -> int:
    print(render(load_config(target, args)[0]), end="")
    return DONE


def cmd_live(target: Target, args) -> int:
    from t3ossimilator.live import wizard
    args.rest = [a for a in args.rest if a != "--"]
    return wizard(args)


def main(argv: "list[str] | None" = None) -> int:
    args = parser().parse_args(argv)
    args.command = args.command or "guided"
    log = (lambda text: print(text, file=sys.stderr, flush=True)) if args.verbose else None
    try:
        return globals()[f"cmd_{args.command.replace('-', '_')}"](Target(args.root, log), args)
    except Problem as problem:
        print(f"t3ossimilator: {problem}", file=sys.stderr)
        return ERROR
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return ERROR
    except KeyboardInterrupt:
        print("\nStopped. `t3ossimilator status` shows if something was changed.", file=sys.stderr)
        return 130
