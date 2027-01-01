"""The system that is changed: this PC, or an installed system mounted by the live USB.

Every read, write and command goes through Target, so the same plan works on both.
"""
import contextlib
import glob
import grp
import os
import pwd
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

STATE = "/var/lib/t3ossimilator"
SAFE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class Problem(Exception):
    """Something that the user has to know. The command stops and prints only the text."""


@dataclass
class Result:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


@dataclass
class User:
    name: str
    uid: int
    gid: int
    home: str
    shell: str


class Target:
    def __init__(self, root: str = "/", log=None) -> None:
        self.root = Path(root).resolve()
        self.offline = self.root != Path("/")
        self.log = log or (lambda text: None)

    # ---------------------------------------------------------------- files
    def path(self, path: str) -> Path:
        """The place of an absolute path of the target. Links in its folders stay inside the target."""
        if not path.startswith("/"):
            raise ValueError(f"not an absolute path: {path}")
        if not self.offline:
            return Path(path)
        here = self.root
        parts = [p for p in path.split("/") if p not in ("", ".")]
        hops = 0
        for index, part in enumerate(parts):
            if part == "..":
                here = here.parent if here != self.root else here
                continue
            here = here / part
            if index < len(parts) - 1 and here.is_symlink():
                hops += 1
                if hops > 40:
                    raise Problem(f"too many links in {path}")
                link = os.readlink(here)
                rest = "/".join(parts[index + 1:])
                base = "/" if link.startswith("/") else "/" + str(here.parent.relative_to(self.root))
                return self.path(os.path.normpath(f"{base}/{link}") + "/" + rest)
        return here

    def exists(self, path: str) -> bool:
        return os.path.lexists(self.path(path))

    def read(self, path: str) -> "bytes | None":
        try:
            return self.path(path).read_bytes()
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return None
        except PermissionError:
            raise Problem(f"cannot read {path}. Run this as root") from None

    def text(self, path: str) -> str:
        """The text of a file, or "" when it is not there or not readable."""
        try:
            return (self.read(path) or b"").decode(errors="replace")
        except (Problem, OSError):
            return ""

    def glob(self, pattern: str) -> list[str]:
        """Target paths that match an absolute pattern."""
        # Not Path.glob: before Python 3.12 that one skips a link whose target is not there.
        return sorted("/" + name for name in glob.glob(pattern.lstrip("/"), root_dir=self.root))

    def write(self, path: str, data: bytes, mode: int, owner: "tuple[int, int]" = (0, 0)) -> None:
        """Replaces the file in one step, so a power cut leaves the old or the new one."""
        with acting_as(owner):
            self._write(path, data, mode)

    def _write(self, path: str, data: bytes, mode: int) -> None:
        place = self.path(path)
        self.make_folders(path)
        temporary = place.with_name(f".{place.name}.t3ossimilator")
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            os.fchmod(f.fileno(), mode)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, place)

    def make_folders(self, path: str) -> None:
        missing, folder = [], os.path.dirname(path)
        while folder != "/" and not os.path.isdir(self.path(folder)):
            missing.append(folder)
            folder = os.path.dirname(folder)
        for folder in reversed(missing):
            place = self.path(folder)
            place.mkdir(mode=0o755)
            os.chmod(place, 0o755)  # the umask does not count

    # ---------------------------------------------------------------- commands
    def run(self, *argv: str, check: bool = False, env: "dict | None" = None, input: "str | None" = None,
            timeout: "float | None" = None, stream: bool = False) -> Result:
        """Runs a command on the target, as the user that runs this program (root for changes)."""
        environment = {"PATH": SAFE_PATH, "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8", "HOME": "/root",
                       "TERM": os.environ.get("TERM", "dumb"), **(env or {})}
        if not self.offline and os.geteuid() != 0:
            environment["HOME"] = os.environ.get("HOME", "/")
        command = ["chroot", str(self.root), *argv] if self.offline else list(argv)
        self.log(f"$ {shlex.join(argv)}")
        try:
            done = subprocess.run(command, env=environment, capture_output=True, text=True, errors="replace",
                                  timeout=timeout, **({"input": input} if input is not None else
                                                      {"stdin": subprocess.DEVNULL}))
            result = Result(done.returncode, done.stdout, done.stderr)
        except FileNotFoundError:
            result = Result(127, "", f"{argv[0]}: not found")
        except subprocess.TimeoutExpired:
            result = Result(124, "", f"{argv[0]}: no answer after {timeout:.0f} s")
        for line in (result.out if stream else "").splitlines() + result.err.splitlines():
            self.log(f"  {line}")
        if check and not result.ok:
            tail = "\n".join((result.err or result.out).strip().splitlines()[-12:])
            raise Problem(f"`{shlex.join(argv)}` failed ({result.code}):\n{tail}")
        return result

    def run_as(self, user: User, script: str, timeout: "float | None" = None, check: bool = False) -> Result:
        """Runs a Bash script as the user, with the user's own service manager."""
        argv = ["bash", "-c", "set -o pipefail; cd; " + script]
        if os.geteuid() == 0:
            argv = ["runuser", "-u", user.name, "--", "env", "-i", f"HOME={user.home}", f"USER={user.name}",
                    f"LOGNAME={user.name}", "SHELL=/bin/bash", "LANG=C.UTF-8", "TERM=dumb",
                    f"PATH={user.home}/.local/bin:{user.home}/.bun/bin:{SAFE_PATH}",
                    f"XDG_RUNTIME_DIR=/run/user/{user.uid}",
                    f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{user.uid}/bus", *argv]
            return self.run(*argv, timeout=timeout, check=check, stream=True)
        session = {k: os.environ[k] for k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS") if k in os.environ}
        session.setdefault("XDG_RUNTIME_DIR", f"/run/user/{user.uid}")
        return self.run(*argv, timeout=timeout, check=check, stream=True, env=session)

    def has(self, command: str) -> bool:
        return any(os.access(self.path(f"{folder}/{command}"), os.X_OK) for folder in SAFE_PATH.split(":"))

    # ---------------------------------------------------------------- accounts
    def users(self) -> list[User]:
        """The people of this PC: accounts with a login shell and a normal user ID."""
        found = []
        for line in self.text("/etc/passwd").splitlines():
            fields = line.split(":")
            if len(fields) == 7 and fields[2].isdigit() and 1000 <= int(fields[2]) < 60000 and \
                    not fields[6].endswith(("nologin", "false")):
                found.append(User(fields[0], int(fields[2]), int(fields[3]), fields[5], fields[6]))
        return found

    def user(self, name: str) -> User:
        for user in self.users():
            if user.name == name:
                return user
        raise Problem(f"there is no user {name!r} with a login shell on this system")


@contextlib.contextmanager
def acting_as(owner: "tuple[int, int]"):
    """Root writes into a home folder with the rights of its user, so a link there cannot lead it to a file of the system."""
    if os.geteuid() != 0 or owner[0] == 0:
        if os.geteuid() == 0 and owner[1] != 0:
            os.setegid(owner[1])
        try:
            yield
        finally:
            if os.geteuid() == 0:
                os.setegid(0)
        return
    os.setegid(owner[1])
    os.seteuid(owner[0])
    try:
        yield
    finally:
        os.seteuid(0)
        os.setegid(0)


def who_runs_this() -> str:
    """The person behind sudo, or ""."""
    name = os.environ.get("SUDO_USER", "")
    if not name and os.geteuid() != 0:
        name = pwd.getpwuid(os.geteuid()).pw_name
    return "" if name == "root" else name


def group_exists(target: Target, name: str) -> bool:
    if not target.offline:
        try:
            grp.getgrnam(name)
            return True
        except KeyError:
            return False
    return any(line.startswith(f"{name}:") for line in target.text("/etc/group").splitlines())
