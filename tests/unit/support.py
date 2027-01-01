"""A made-up PC in a temporary folder. Commands are recorded, and never run."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from t3ossimilator import packages, planner  # noqa: E402
from t3ossimilator.config import Config  # noqa: E402
from t3ossimilator.target import Result, Target  # noqa: E402

RELEASES = {
    "debian": 'ID=debian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\nPRETTY_NAME="Debian GNU/Linux 13 (trixie)"\n',
    "ubuntu": 'ID=ubuntu\nID_LIKE=debian\nVERSION_ID="22.04"\nVERSION_CODENAME=jammy\nPRETTY_NAME="Ubuntu 22.04.5 LTS"\n',
    "arch": 'ID=arch\nPRETTY_NAME="Arch Linux"\n',
    "omarchy": 'ID=omarchy\nID_LIKE=arch\nVERSION_ID=4.6.1\nPRETTY_NAME="Omarchy"\n',
    "mint": 'ID=linuxmint\nID_LIKE="ubuntu debian"\nVERSION_ID="22"\nPRETTY_NAME="Linux Mint 22"\n',
    "fedora": 'ID=fedora\nVERSION_ID=43\nPRETTY_NAME="Fedora 43"\n',
}
PASSWD = "root:x:0:0:root:/root:/bin/bash\ndev:x:1000:1000:Dev:/home/dev:/bin/bash\nnobody:x:65534:65534::/:/usr/sbin/nologin\n"


class FakeTarget(Target):
    """Files are real, below a folder. Commands get an answer from `answers`, or fail."""

    def __init__(self, root: str) -> None:
        super().__init__(root)
        self.ran: list[str] = []
        self.answers: dict[str, Result] = {}
        self.units: dict[str, str] = {}

    def run(self, *argv, **_):
        line = " ".join(argv)
        self.ran.append(line)
        for start, result in self.answers.items():
            if line.startswith(start):
                return result
        if argv[0] == "systemctl":
            names = [a for a in argv[2:] if not a.startswith("-")]
            if argv[1] in ("enable", "disable", "mask", "unmask"):
                self.units.update({n: {"enable": "enabled", "mask": "masked"}.get(argv[1], "disabled") for n in names})
                return Result(0, "", "")
            if argv[1] == "is-enabled":
                state = self.units.get(names[0], "disabled")
                return Result(0 if state == "enabled" else 1, state + "\n", "")
        return Result(1, "", "not faked")

    def run_as(self, user, script, **_):
        return self.run(f"{user.name}:", script)


class FakePackages(packages.Backend):
    """Packages with dependencies, that are installed and removed in memory."""

    def __init__(self, target) -> None:
        super().__init__(target)
        self.have = {"base-files": "1", "openssh-server": "9", "cups": "2", "printer-app": "1", "editor": "1"}
        self.source = {**self.have, "git": "2", "git-lib": "1", "jq": "1"}
        self.needs = {"git": ["git-lib"], "printer-app": ["cups"]}
        self.bad: set[str] = set()

    def _list(self): return dict(self.have)
    def available(self, names): return {n for n in names if n in self.source}

    def preview_install(self, names):
        wanted = {n: self.source[n] for name in names for n in [name, *self.needs.get(name, [])] if n not in self.have}
        return packages.Preview(install=wanted)

    def install(self, names):
        self.have.update(self.preview_install(names).install)
        self.changed()

    def preview_remove(self, names):
        gone = set(names) & set(self.have)
        while more := {n for n in self.have if set(self.needs.get(n, [])) & gone} - gone:
            gone |= more
        return packages.Preview(remove=sorted(gone))

    def remove(self, names):
        for name in names:
            del self.have[name]
        self.changed()

    def essential(self): return {"base-files"}
    def orphans(self): return []
    def owner(self, path): return ""
    def sizes(self, names): return {n: 1 << 20 for n in names}
    def health(self): return ""
    def refresh(self): pass


class PC(unittest.TestCase):
    distro = "debian"

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.put("/etc/os-release", RELEASES[self.distro])
        self.put("/etc/passwd", PASSWD)
        self.put("/etc/group", "root:x:0:\nsudo:x:27:dev\n")
        self.put("/etc/hostname", "testpc\n")
        (self.root / "home/dev").mkdir(parents=True)
        self.target = FakeTarget(str(self.root))
        self.packages = FakePackages(self.target)
        # The tests do not run as root, and need no root.
        for patch in (mock.patch.dict(planner.BACKENDS, {n: lambda _: self.packages for n in ("apt", "pacman")}), mock.patch("os.geteuid", lambda: 0),
                      mock.patch("os.seteuid", lambda _: None), mock.patch("os.setegid", lambda _: None)):
            patch.start()
            self.addCleanup(patch.stop)

    def put(self, path: str, text: str) -> Path:
        place = self.root / path.lstrip("/")
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(text)
        return place

    def get(self, path: str) -> str:
        return (self.root / path.lstrip("/")).read_text()

    def engine(self, **config) -> planner.Engine:
        reset = config.pop("reset", False)
        return planner.Engine(self.target, Config(**{"user": "dev", "preset": "none", **config}), reset=reset)

    def apply(self, **config):
        engine = self.engine(**config)
        return engine, *engine.apply(engine.plan(), lambda text: None)

    def files(self) -> dict:
        return {str(p.relative_to(self.root)): (p.read_bytes(), p.stat().st_mode) for p in self.root.rglob("*")
                if p.is_file() and not p.is_symlink() and "var/lib/t3ossimilator" not in str(p)}
