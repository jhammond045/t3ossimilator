"""The kinds of change. Each one can say if it is needed, show itself, apply and be undone.

An action writes what undo needs into the journal before it changes anything. Undo works from
the journal alone, so a newer version of this program can undo the runs of an older one.
"""
import difflib
import hashlib
import json
import os
import re
import shlex
from dataclasses import dataclass, field
from typing import Callable, Optional

from t3ossimilator.journal import Run
from t3ossimilator.packages import Backend
from t3ossimilator.target import Problem, Target, User

OK, TODO, KEEP, WAIT = "ok", "change", "keep", "later"


@dataclass
class State:
    status: str  # OK: nothing to do. TODO: would change. KEEP: a local change stays. WAIT: needs the running system
    detail: str = ""


@dataclass
class Context:
    """What actions can use."""
    target: Target
    packages: Backend
    managed: dict[str, str] = field(default_factory=dict)  # path -> hash of what this program wrote
    units: set[str] = field(default_factory=set)  # units that this program turned on
    reset: bool = False  # --reset-drift: replace local changes too
    pending_sources: bool = False  # the plan adds a package source, so more packages can appear


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Action:
    id: str
    why: str = ""
    risks: frozenset = frozenset()
    online: bool = False  # needs the running system, so the live USB leaves it for the next start
    after: tuple = ()  # names of TRIGGERS to run when this changed something
    restart: bool = False  # counts only after a restart of the PC

    kind = ""

    def check(self, ctx: Context) -> State: raise NotImplementedError
    def preview(self, ctx: Context) -> list[str]: return []
    def begin(self, ctx: Context, run: Run) -> dict: return {}
    def apply(self, ctx: Context, run: Run) -> dict: raise NotImplementedError

    def describe(self) -> str:
        return self.id


# ---------------------------------------------------------------------- files

@dataclass
class File(Action):
    path: str = ""
    content: bytes = b""
    mode: int = 0o644
    owner: tuple = (0, 0)
    foreign: str = "replace"  # a file there that is not ours: replace (with a backup), or keep
    validate: Optional[Callable[[Context], str]] = None  # returns a problem, and the file goes back
    secret: bool = False
    once: bool = False  # make it when it is missing, and never again

    kind = "file"

    def wanted(self, ctx: Context, old: "bytes | None") -> bytes:
        return self.content

    def check(self, ctx: Context) -> State:
        place = ctx.target.path(self.path)
        if place.is_symlink():
            return State(KEEP, "is a link that somebody made")
        try:
            old = ctx.target.read(self.path)
        except Problem:
            return State(TODO, "not readable without root")
        if old is None:
            if self.path in ctx.managed and not ctx.reset:
                return State(KEEP, "was removed on this PC after an earlier run")
            return State(TODO, "new file")
        if self.once:
            return State(OK)
        wanted = self.wanted(ctx, old)
        if old == wanted:
            return State(OK) if (os.stat(place).st_mode & 0o7777) == self.mode else State(TODO, "other permissions")
        if ctx.reset:
            return State(TODO, "replaces a local change")
        if self.path in ctx.managed:
            return State(TODO, "new version") if digest(old) == ctx.managed[self.path] else \
                State(KEEP, "was changed on this PC after an earlier run")
        if self.foreign == "keep":
            return State(KEEP, "exists already and is not from t3ossimilator")
        return State(TODO, "changes an existing file")

    def preview(self, ctx: Context) -> list[str]:
        if self.secret:
            return ["(content not shown)"]
        try:
            old = ctx.target.read(self.path)
        except Problem:
            return []
        new = self.wanted(ctx, old)
        try:
            before, after = (old or b"").decode().splitlines(), new.decode().splitlines()
        except UnicodeDecodeError:
            return [f"(binary, {len(new)} bytes)"]
        return list(difflib.unified_diff(before, after, self.path if old is not None else "/dev/null", self.path,
                                         lineterm="", n=2))

    def begin(self, ctx: Context, run: Run) -> dict:
        self._new = self.wanted(ctx, ctx.target.read(self.path))
        return {"path": self.path, "sha256": digest(self._new), "folders": missing_folders(ctx, self.path), **run.save_file(self.path)}

    def apply(self, ctx: Context, run: Run) -> dict:
        ctx.target.write(self.path, self._new, self.mode, self.owner)
        if self.validate and (problem := self.validate(ctx)):
            raise Problem(f"{self.path} was refused, and the old one is back: {problem}")
        ctx.managed[self.path] = digest(self._new)
        return {}

    def describe(self) -> str:
        return self.path


def missing_folders(ctx: Context, path: str) -> list[str]:
    """The folders that have to be made for this file, the deepest first."""
    out, folder = [], os.path.dirname(path)
    while folder != "/" and not ctx.target.exists(folder):
        out.append(folder)
        folder = os.path.dirname(folder)
    return out


@dataclass
class Block(File):
    """A marked block in a file that belongs to somebody else. The rest of the file stays."""
    first: bool = False  # at the top, for a .bashrc that returns early
    comment: str = "#"

    def marks(self) -> tuple[str, str]:
        end = " -->" if self.comment == "<!--" else ""
        return (f"{self.comment} >>> t3ossimilator {self.id}{end}", f"{self.comment} <<< t3ossimilator {self.id}{end}")

    def wanted(self, ctx: Context, old: "bytes | None") -> bytes:
        start, end = self.marks()
        text = (old or b"").decode(errors="surrogateescape")
        block = f"{start}\n{self.content.decode().strip()}\n{end}\n"
        pattern = re.compile(re.escape(start) + r"\n.*?" + re.escape(end) + r"\n?", re.S)
        if pattern.search(text):
            text = pattern.sub(lambda _: block, text, count=1)
        elif self.first:
            text = block + text
        else:
            text = text + ("" if not text or text.endswith("\n") else "\n") + block
        return text.encode(errors="surrogateescape")

    def check(self, ctx: Context) -> State:
        try:
            old = ctx.target.read(self.path)
        except Problem:
            return State(TODO, "not readable without root")
        if old is not None and self.wanted(ctx, old) == old:
            return State(OK)
        start = self.marks()[0].encode()
        if self.path in ctx.managed and (old is None or start not in old) and not ctx.reset:
            return State(KEEP, "the block was removed on this PC after an earlier run")
        return State(TODO, "new file" if old is None else "updates its block" if start in old else "adds a block")

    def begin(self, ctx: Context, run: Run) -> dict:
        place = ctx.target.path(self.path)
        if place.exists():
            st = os.stat(place)
            self.mode, self.owner = st.st_mode & 0o7777, (st.st_uid, st.st_gid)
        return {**super().begin(ctx, run), "block": list(self.marks())}


@dataclass
class Json(File):
    """Adds settings to a JSON file. A setting that is there already stays."""
    settings: dict = field(default_factory=dict)

    def wanted(self, ctx: Context, old: "bytes | None") -> bytes:
        try:
            current = json.loads(old) if old and old.strip() else {}
        except ValueError:
            raise Problem(f"{self.path} is not valid JSON, so it stays as it is") from None
        merged = merge(current, self.settings)
        return old if old and merged == current else (json.dumps(merged, indent=2, ensure_ascii=False) + "\n").encode()

    def check(self, ctx: Context) -> State:
        try:
            old = ctx.target.read(self.path)
            wanted = self.wanted(ctx, old)
        except Problem as problem:
            return State(KEEP, str(problem))
        if old == wanted:
            return State(OK)
        if old is not None and self.path in ctx.managed and digest(old) != ctx.managed[self.path] and not ctx.reset:
            return State(KEEP, "was changed on this PC after an earlier run")
        return State(TODO, "adds settings" if old is not None else "new file")


def merge(current: dict, extra: dict) -> dict:
    out = dict(current)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        elif isinstance(value, list) and isinstance(out.get(key), list):
            out[key] = out[key] + [item for item in value if item not in out[key]]
        else:
            out.setdefault(key, value)
    return out


@dataclass
class Link(Action):
    path: str = ""
    to: str = ""
    kind = "link"

    def check(self, ctx: Context) -> State:
        place = ctx.target.path(self.path)
        if place.is_symlink() and os.readlink(place) == self.to:
            return State(OK)
        if os.path.lexists(place):
            return State(KEEP, "exists already and is not from t3ossimilator")
        return State(TODO, f"link to {self.to}")

    def begin(self, ctx: Context, run: Run) -> dict:
        return {"path": self.path, "to": self.to, "folders": missing_folders(ctx, self.path), **run.save_file(self.path)}

    def apply(self, ctx: Context, run: Run) -> dict:
        ctx.target.make_folders(self.path)
        os.symlink(self.to, ctx.target.path(self.path))
        return {}

    def describe(self) -> str:
        return f"{self.path} -> {self.to}"


# ---------------------------------------------------------------------- packages

@dataclass
class Install(Action):
    names: list = field(default_factory=list)
    kind = "install"

    def missing(self, ctx: Context) -> list[str]:
        names = ctx.packages.expand(self.names) if hasattr(ctx.packages, "expand") else self.names
        return [n for n in names if n not in ctx.packages.installed()]

    def split(self, ctx: Context) -> tuple[list[str], list[str]]:
        """Missing packages that the package sources have, and those that they lack."""
        missing = self.missing(ctx)
        have = ctx.packages.available(missing)
        return [n for n in missing if n in have], [n for n in missing if n not in have]

    def check(self, ctx: Context) -> State:
        get, lacking = self.split(ctx)
        note = f"; not in the package sources: {' '.join(lacking)}" if lacking else ""
        if lacking and ctx.pending_sources:
            return State(TODO, f"{len(get) + len(lacking)} packages, {' '.join(lacking)} from a new package source")
        if not get:
            return State(OK, note.lstrip("; "))
        preview = ctx.packages.preview_install(get)
        if preview.error:
            return State(KEEP, f"cannot install: {preview.error}")
        if preview.remove:
            return State(KEEP, f"would remove {' '.join(preview.remove)}, so this is left out")
        return State(TODO, f"{len(get)} packages, {len(preview.install)} with dependencies{note}")

    def preview(self, ctx: Context) -> list[str]:
        get, _ = self.split(ctx)
        plan = ctx.packages.preview_install(get).install if get else {}
        extra = sorted(set(plan) - set(get))
        return [f"install: {' '.join(self.missing(ctx))}"] + ([f"with dependencies: {' '.join(extra)}"] if extra else [])

    def begin(self, ctx: Context, run: Run) -> dict:
        self._before = dict(ctx.packages.installed())
        self._get = self.split(ctx)[0]
        return {"asked": self._get, "planned": sorted(ctx.packages.preview_install(self._get).install)}

    def apply(self, ctx: Context, run: Run) -> dict:
        ctx.packages.install(self._get)
        return {"added": sorted(set(ctx.packages.installed()) - set(self._before))}

    def describe(self) -> str:
        return "packages " + " ".join(self.names)


@dataclass
class Remove(Action):
    """Removes exactly these packages. slim.py makes the complete list and checks it first."""
    names: list = field(default_factory=list)
    kind = "remove"

    def check(self, ctx: Context) -> State:
        left = [n for n in self.names if n in ctx.packages.installed()]
        return State(TODO, f"{len(left)} packages") if left else State(OK)

    def preview(self, ctx: Context) -> list[str]:
        return [f"REMOVE: {' '.join(self.names)}"]

    def begin(self, ctx: Context, run: Run) -> dict:
        versions = ctx.packages.installed()
        return {"removed": {n: versions[n] for n in self.names if n in versions}}

    def apply(self, ctx: Context, run: Run) -> dict:
        names = [n for n in self.names if n in ctx.packages.installed()]
        planned = set(ctx.packages.preview_remove(names).remove)
        if extra := planned - set(self.names):
            raise Problem(f"this would now also remove {' '.join(sorted(extra))}. Nothing was removed. Make a new plan")
        ctx.packages.remove(names)
        return {}

    def describe(self) -> str:
        return "remove " + " ".join(self.names)


# ---------------------------------------------------------------------- services

@dataclass
class Unit(Action):
    """Turns units on or off, or masks them. scope: system, global (every user), or user."""
    names: list = field(default_factory=list)
    want: str = "enabled"  # enabled, disabled, masked
    start: bool = True
    scope: str = "system"
    user: Optional[User] = None
    kind = "unit"

    def ctl(self, ctx: Context, *args: str):
        return systemctl(ctx.target, self.scope, self.user, *args)

    def states(self, ctx: Context) -> dict[str, str]:
        out = {}
        for name in self.names:
            result = self.ctl(ctx, "is-enabled", name)
            out[name] = (result.out.strip().splitlines() or ["missing"])[0]
        return out

    def satisfied(self, ctx: Context, name: str, state: str) -> bool:
        if self.want == "masked":
            return state == "masked"
        if self.want == "disabled":
            return state in ("disabled", "masked", "missing", "static", "not-found") and not self.active(ctx, name)
        enabled = state in ("enabled", "alias", "static", "enabled-runtime", "indirect", "generated")
        return enabled and (not self.start or ctx.target.offline or self.scope == "global" or self.active(ctx, name)
                            or not self.expected(ctx, name))

    def active(self, ctx: Context, name: str) -> bool:
        return not ctx.target.offline and self.ctl(ctx, "is-active", name).out.strip() in ("active", "activating")

    def expected(self, ctx: Context, name: str) -> bool:
        """Not for a unit whose conditions say that this PC does not need it."""
        return self.ctl(ctx, "show", "-p", "ConditionResult", "--value", name).out.strip() != "no" or \
            not self.ctl(ctx, "show", "-p", "ConditionTimestamp", "--value", name).out.strip()

    def check(self, ctx: Context) -> State:
        turned_off = []
        todo = []
        for name, state in self.states(ctx).items():
            if self.satisfied(ctx, name, state):
                continue
            if self.want == "enabled" and name in ctx.units and state in ("disabled", "masked") and not ctx.reset:
                turned_off.append(name)
            elif self.want == "enabled" and state == "masked" and not ctx.reset:
                turned_off.append(name)
            else:
                todo.append(name)
        if todo:
            return State(TODO, f"{self.want}: {' '.join(todo)}")
        return State(KEEP, f"somebody turned off {' '.join(turned_off)}") if turned_off else State(OK)

    def begin(self, ctx: Context, run: Run) -> dict:
        before = self.states(ctx)
        return {"scope": self.scope, "user": self.user.name if self.user else "", "want": self.want,
                "units": {n: {"state": s, "active": self.active(ctx, n)} for n, s in before.items()}}

    def apply(self, ctx: Context, run: Run) -> dict:
        names = [n for n, s in self.states(ctx).items() if not self.satisfied(ctx, n, s)]
        if not ctx.target.offline:
            self.ctl(ctx, "daemon-reload") if self.scope != "global" else None
        verb = {"enabled": "enable", "disabled": "disable", "masked": "mask"}[self.want]
        now = ["--now"] if (self.start and self.scope != "global" and not ctx.target.offline
                            and self.want != "masked") else []
        result = self.ctl(ctx, verb, *now, *names)
        if not result.ok:
            raise Problem(f"systemctl {verb} {' '.join(names)}: {result.err.strip()}")
        return {}

    def describe(self) -> str:
        return f"{self.want} {'' if self.scope == 'system' else self.scope + ' '}{' '.join(self.names)}"


def systemctl(target: Target, scope: str, user: "User | None", *args: str):
    if scope == "user":
        return target.run_as(user, "systemctl --user " + shlex.join(args), timeout=120)
    return target.run("systemctl", *(["--global"] if scope == "global" else []), *args, timeout=300)


# ---------------------------------------------------------------------- accounts and commands

@dataclass
class Groups(Action):
    user: Optional[User] = None
    groups: list = field(default_factory=list)
    kind = "groups"

    def missing(self, ctx: Context) -> list[str]:
        members = {f[0]: f[3].split(",") for f in
                   (line.split(":") for line in ctx.target.text("/etc/group").splitlines()) if len(f) == 4}
        return [g for g in self.groups if g in members and self.user.name not in members[g]]

    def check(self, ctx: Context) -> State:
        missing = self.missing(ctx)
        return State(TODO, f"add {self.user.name} to {' '.join(missing)}") if missing else State(OK)

    def begin(self, ctx: Context, run: Run) -> dict:
        self._add = self.missing(ctx)
        return {"user": self.user.name, "groups": self._add}

    def apply(self, ctx: Context, run: Run) -> dict:
        ctx.target.run("usermod", "-aG", ",".join(self._add), self.user.name, check=True)
        return {}

    def describe(self) -> str:
        return f"groups {' '.join(self.groups)} for {self.user.name}"


@dataclass
class Command(Action):
    """A command with a test that says if it is done. undo is a command too, or "" when there is none."""
    test: str = ""
    do: str = ""
    undo: str = ""
    user: Optional[User] = None
    timeout: int = 900
    optional: bool = False  # a failure is reported, and the run goes on
    shows: str = ""
    kind = "command"

    def _run(self, ctx: Context, script: str, timeout: int):
        if self.user:
            return ctx.target.run_as(self.user, script, timeout=timeout)
        return ctx.target.run("bash", "-c", "set -o pipefail; " + script, timeout=timeout, stream=True)

    def check(self, ctx: Context) -> State:
        if self.online and ctx.target.offline:
            return State(WAIT, "at the next start")
        if self.user and os.geteuid() not in (0, self.user.uid):
            return State(TODO, "cannot check without root")
        return State(OK) if self._run(ctx, self.test, 60).ok else State(TODO, self.shows)

    def preview(self, ctx: Context) -> list[str]:
        return [f"run{' as ' + self.user.name if self.user else ''}: {line}" for line in self.do.strip().splitlines()]

    def begin(self, ctx: Context, run: Run) -> dict:
        self._shell = shell_files(ctx, self.user)
        return {"undo": self.undo, "user": self.user.name if self.user else ""}

    def apply(self, ctx: Context, run: Run) -> dict:
        try:
            self._apply(ctx, run)
        except Problem:
            if edits := shell_edits(self._shell, shell_files(ctx, self.user)):  # also half an installer leaves lines
                run.append({"event": "edits", "id": self.id, "edits": edits})
            raise
        edits = shell_edits(self._shell, shell_files(ctx, self.user))
        return {"edits": edits} if edits else {}

    def _apply(self, ctx: Context, run: Run) -> None:
        result = self._run(ctx, self.do, self.timeout)
        log = run.save_log(self.id, f"{self.do}\n--- exit {result.code}\n{result.out}\n--- stderr\n{result.err}")
        if not result.ok:
            lines = (result.err + "\n" + result.out).strip().splitlines()
            # Installers of many tools name what is missing in the middle of their output.
            named = [line for line in lines[:-8] if re.match(r"\s*(MISS|WARN|ERROR|error|E:)", line)][-8:]
            raise Problem(f"{self.id} failed ({result.code}). Everything that it said: {log}\n" + "\n".join(named + lines[-8:]))
        if not self._run(ctx, self.test, 60).ok:
            raise Problem(f"{self.id} ran, but its check still fails: {self.test}")


# Installers of other projects add lines to these, and nobody asked them to.
SHELL_FILES = (".bashrc", ".profile", ".bash_profile", ".zshrc", ".zshenv", ".zprofile", ".config/fish/config.fish")


def shell_files(ctx: Context, user: "User | None") -> dict[str, "str | None"]:
    """path -> text, or None for a file that is not there. Links belong to a dotfile manager and are left alone."""
    out: dict[str, "str | None"] = {}
    for name in SHELL_FILES if user else ():
        path = f"{user.home}/{name}"
        if not ctx.target.path(path).is_symlink():
            data = ctx.target.read(path)
            out[path] = None if data is None else data.decode(errors="surrogateescape")
    return out


def shell_edits(before: dict, after: dict) -> list[dict]:
    """What changed between two states, as blocks of text that undo can find again."""
    out = []
    for path, new in after.items():
        old = before.get(path)
        if new is None or new == old or path not in before:
            continue
        a, b = (old or "").splitlines(True), new.splitlines(True)
        blocks = [["".join(a[i1:i2]), "".join(b[j1:j2])] for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if tag != "equal"]
        out.append({"path": path, "new": old is None, "blocks": blocks})
    return out


def undo_edits(ctx: Context, edits: list) -> list[str]:
    """Takes the lines of an installer out again. The lines of the user stay, also newer ones."""
    left = []
    for edit in reversed(edits):
        path, place = edit["path"], ctx.target.path(edit["path"])
        data = None if place.is_symlink() else ctx.target.read(path)
        if data is None:
            continue
        text = data.decode(errors="surrogateescape")
        for old, new in reversed(edit["blocks"]):
            at = text.rfind(new) if new else -1
            if at < 0:
                left.append(f"{path}: lines of an installer were changed since, so they stay")
                continue
            text = text[:at] + old + text[at + len(new):]
        if edit["new"] and not text.strip():
            os.unlink(place)
        else:
            st = os.stat(place)
            ctx.target.write(path, text.encode(errors="surrogateescape"), st.st_mode & 0o7777, (st.st_uid, st.st_gid))
    return left


# ---------------------------------------------------------------------- what follows a change

def reload_systemd(ctx: Context) -> None:
    ctx.target.run("systemctl", "daemon-reload", timeout=60)


def reload_sysctl(ctx: Context) -> None:
    ctx.target.run("sysctl", "--system", timeout=60)


def reload_logind(ctx: Context) -> None:
    ctx.target.run("systemctl", "reload", "systemd-logind", timeout=60)


def reload_sshd(ctx: Context) -> None:
    # Reload, not restart: open connections stay. Debian calls it ssh, Arch Linux sshd.
    for name in ("ssh", "sshd"):
        if ctx.target.run("systemctl", "is-active", name).out.strip() == "active":
            ctx.target.run("systemctl", "reload", name, check=True, timeout=60)


def reload_udev(ctx: Context) -> None:
    ctx.target.run("udevadm", "control", "--reload", timeout=60)


def refresh_packages(ctx: Context) -> None:
    ctx.packages.refresh()


def make_tmpfiles(ctx: Context) -> None:
    for name in ctx.target.glob("/etc/tmpfiles.d/*t3os*.conf"):
        ctx.target.run("systemd-tmpfiles", "--create", name, timeout=60)


TRIGGERS: dict[str, Callable[[Context], None]] = {
    "systemd": reload_systemd, "sysctl": reload_sysctl, "logind": reload_logind, "sshd": reload_sshd,
    "udev": reload_udev, "tmpfiles": make_tmpfiles, "packages": refresh_packages}
OFFLINE_TRIGGERS = {"packages"}


# ---------------------------------------------------------------------- undo, from the journal alone

def undo(ctx: Context, run: Run, record: dict, protected: "set[str]", force: bool = False) -> str:
    """Undoes one recorded change. Returns "" when it is undone, or why something was left."""
    note = {"file": undo_file, "link": undo_file, "install": undo_install, "remove": undo_remove, "unit": undo_unit,
            "groups": undo_groups, "command": undo_command}[record["kind"]](ctx, run, record, protected, force)
    for folder in record.get("folders", []):  # that the run made
        place = ctx.target.path(folder)
        try:
            if os.listdir(place) == [".uuid"]:  # fontconfig puts one into each font folder
                os.unlink(place / ".uuid")
            os.rmdir(place)
        except OSError:
            break  # something else is in it
    return note


def undo_file(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    path, target = record["path"], ctx.target
    place = target.path(path)
    if record["kind"] == "link":
        if place.is_symlink() and os.readlink(place) == record["to"]:
            os.unlink(place)
        return ""
    now = None if place.is_symlink() else target.read(path)
    if now is None and not place.is_symlink():
        if record["was"] == "missing":
            return ""
        if record["done"] and not force:
            return f"{path} was removed after the run, so it stays removed"
    old = (run.folder / "files" / record["saved"]).read_bytes() if record["was"] == "file" else None
    if now is not None and digest(now) != record["sha256"] and now != old and not force:
        if "block" in record:  # only our block goes. The user's own lines stay
            start, end = (re.escape(mark) for mark in record["block"])
            text = re.sub(start + r"\n.*?" + end + r"\n?", "", now.decode(errors="surrogateescape"), count=1, flags=re.S)
            st = os.stat(place)
            target.write(path, text.encode(errors="surrogateescape"), st.st_mode & 0o7777, (st.st_uid, st.st_gid))
            return ""
        return f"{path} was changed after the run, so it stays. Its old version is {run.folder}/files/{record.get('saved', '-')}"
    if record["was"] == "missing":
        os.unlink(place)
    elif record["was"] == "link":
        if os.path.lexists(place):
            os.unlink(place)
        os.symlink(record["link"], place)
    else:
        target.write(path, old, int(record["mode"], 8), tuple(record["owner"]))
    return ""


def undo_install(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    installed = ctx.packages.installed()
    # A run that was cut off has no list of what it added. What it planned is the best answer.
    before = {line.split(" ")[0] for line in (run.folder / "packages.txt").read_text().splitlines()}
    added = record.get("added", [n for n in record.get("planned", []) if n not in before])
    names = [n for n in added if n in installed]

    def blocked(some: list) -> set:
        """What must stay and would go with these: packages from before the run or from later, and what is in use."""
        gone = set(ctx.packages.preview_remove(some).remove)
        return (gone - set(added)) | (gone & protected)

    def guilty(some: list) -> list:
        # Halves, because a preview takes a second and a run can add hundreds of packages.
        if not some or not blocked(some):
            return []
        middle = len(some) // 2
        return guilty(some[:middle]) + guilty(some[middle:]) if middle else some
    if names and (problem := ctx.packages.preview_remove(names).error):
        return f"cannot remove the packages that the run installed: {problem}"
    kept = guilty(names)
    names = [n for n in names if n not in kept]
    if names:
        ctx.packages.remove(names)
    return f"still needed, so they stay: {' '.join(kept)}" if kept else ""


def undo_remove(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    names = [n for n in record["removed"] if n not in ctx.packages.installed()]
    have = ctx.packages.available(names)
    get = [n for n in names if n in have]
    if get:
        ctx.packages.install(get)
    gone = [n for n in names if n not in have]
    return f"no package source has these any more: {' '.join(gone)}" if gone else ""


def undo_unit(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    user = ctx.target.user(record["user"]) if record["user"] else None
    def ctl(*args: str):
        return systemctl(ctx.target, record["scope"], user, *args)
    live = not ctx.target.offline and record["scope"] != "global"
    for name, old in record["units"].items():
        if record["want"] == "masked":
            if old["state"] != "masked":
                ctl("unmask", name)
        elif record["want"] == "disabled":
            if old["state"] in ("enabled", "enabled-runtime"):
                ctl("enable", name)
            if live and old["active"]:
                ctl("start", name)
        elif old["state"] not in ("enabled", "enabled-runtime"):
            ctl("disable", *(["--now"] if live and not old["active"] else []), name)
        elif live and not old["active"]:
            ctl("stop", name)
    return ""


def undo_groups(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    for group in record["groups"]:
        ctx.target.run("gpasswd", "-d", record["user"], group)
    return ""


def undo_command(ctx: Context, run: Run, record: dict, protected: set, force: bool) -> str:
    left = undo_edits(ctx, record.get("edits", []))
    if not record["undo"]:
        return "; ".join([f"what {record['id']} installed in the home folder stays. docs/RECOVERY.md says where it is", *left])
    if record["user"]:
        result = ctx.target.run_as(ctx.target.user(record["user"]), record["undo"], timeout=300)
    else:
        result = ctx.target.run("bash", "-c", record["undo"], timeout=300)
    return "" if result.ok else f"undo of {record['id']} failed: {(result.err or result.out).strip()[-200:]}"
