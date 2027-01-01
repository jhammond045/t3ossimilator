"""The package managers. A backend answers questions, previews exactly, and installs or removes.

To support another family of distributions, write a class with these methods and add it to
BACKENDS. A distribution of a family that is here needs only a file in data/distros/.
"""
import functools
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from t3ossimilator.target import Problem, Target


@dataclass
class Preview:
    """What one transaction would do."""
    install: dict[str, str] = field(default_factory=dict)
    remove: list[str] = field(default_factory=list)
    error: str = ""


def remembered(method):
    """Keeps an answer until packages change. A plan asks the same questions many times, and each can take a second."""
    @functools.wraps(method)
    def ask(self, *args):
        key = (method.__name__, *(tuple(a) if isinstance(a, list) else a for a in args))
        if key not in self._answers:
            self._answers[key] = method(self, *args)
        return self._answers[key]
    return ask


class Backend(ABC):
    name = ""

    def __init__(self, target: Target) -> None:
        self.target = target
        self._installed: "dict[str, str] | None" = None
        self._answers: dict = {}

    def installed(self) -> dict[str, str]:
        """name -> version."""
        if self._installed is None:
            self._installed = self._list()
        return self._installed

    def changed(self) -> None:
        self._installed = None
        self._answers.clear()

    @abstractmethod
    def _list(self) -> dict[str, str]: ...
    @abstractmethod
    def available(self, names: list[str]) -> set[str]: ...
    @abstractmethod
    def preview_install(self, names: list[str]) -> Preview: ...
    @abstractmethod
    def install(self, names: list[str]) -> None: ...
    @abstractmethod
    def preview_remove(self, names: list[str]) -> Preview: ...
    @abstractmethod
    def remove(self, names: list[str]) -> None: ...
    @abstractmethod
    def essential(self) -> set[str]: ...
    @abstractmethod
    def orphans(self) -> list[str]: ...
    @abstractmethod
    def owner(self, path: str) -> str: ...
    @abstractmethod
    def sizes(self, names: list[str]) -> dict[str, int]: ...
    @abstractmethod
    def health(self) -> str: ...
    @abstractmethod
    def refresh(self) -> None: ...


class Apt(Backend):
    name = "apt"
    ENV = {"DEBIAN_FRONTEND": "noninteractive", "NEEDRESTART_MODE": "l", "APT_LISTCHANGES_FRONTEND": "none"}
    # Keep configuration files that somebody changed, without a question.
    OPTIONS = ["-y", "-o", "DPkg::Lock::Timeout=600", "-o", "Dpkg::Options::=--force-confdef",
               "-o", "Dpkg::Options::=--force-confold"]

    def _list(self) -> dict[str, str]:
        out = self.target.run("dpkg-query", "-W", "-f", "${db:Status-Status}\t${Package}\t${Version}\n", check=True).out
        rows = (line.split("\t") for line in out.splitlines())
        return {row[1]: row[2] for row in rows if row[0] == "installed"}

    @remembered
    def available(self, names: list[str]) -> set[str]:
        if not names:
            return set()
        found, name = set(), ""
        for line in self.target.run("apt-cache", "policy", *names).out.splitlines():
            if not line.startswith(" "):
                name = line.rstrip(":").partition(":")[0]
            elif line.startswith("  Candidate:") and "(none)" not in line:
                found.add(name)
        return found

    @remembered
    def _simulate(self, *args: str) -> Preview:
        result = self.target.run("apt-get", "-s", *args, env=self.ENV)
        if not result.ok:
            return Preview(error="\n".join((result.err or result.out).strip().splitlines()[-8:]))
        preview = Preview()
        for line in result.out.splitlines():
            if match := re.match(r"Inst (\S+) .*?\((\S+)", line):
                preview.install[match[1]] = match[2]
            elif match := re.match(r"(?:Remv|Purg) (\S+)", line):
                preview.remove.append(match[1].partition(":")[0])
        preview.remove = sorted(set(preview.remove))
        return preview

    def preview_install(self, names: list[str]) -> Preview:
        return self._simulate("install", *names)

    def install(self, names: list[str]) -> None:
        # --no-remove: an install never removes a package, whatever changed since the preview.
        self.target.run("apt-get", "install", "--no-remove", *self.OPTIONS, *names, env=self.ENV, check=True, stream=True)
        self.changed()

    def preview_remove(self, names: list[str]) -> Preview:
        return self._simulate("remove", "--no-auto-remove", *names)

    def remove(self, names: list[str]) -> None:
        # Not purge: the configuration stays, so a rollback gets it back.
        self.target.run("apt-get", "remove", "--no-auto-remove", *self.OPTIONS, *names, env=self.ENV, check=True, stream=True)
        self.changed()

    @remembered
    def essential(self) -> set[str]:
        out = self.target.run("dpkg-query", "-W", "-f", "${Package}\t${Essential}\t${Priority}\t${Protected}\n").out
        return {row[0] for row in (line.split("\t") for line in out.splitlines())
                if len(row) == 4 and (row[1] == "yes" or row[2] in ("required", "important") or row[3] == "yes")}

    def orphans(self) -> list[str]:
        return self._simulate("autoremove").remove

    @remembered
    def owner(self, path: str) -> str:
        for candidate in (path, path.removeprefix("/usr"), "/usr" + path):  # merged /usr
            line = self.target.run("dpkg-query", "-S", candidate).out.partition(": ")
            if line[1]:
                return line[0].split(",")[0].partition(":")[0]
        return ""

    @remembered
    def sizes(self, names: list[str]) -> dict[str, int]:
        if not names:
            return {}
        out = self.target.run("dpkg-query", "-W", "-f", "${Package}\t${Installed-Size}\n", *names).out
        rows = (line.split("\t") for line in out.splitlines())
        return {row[0]: int(row[1] or 0) * 1024 for row in rows}

    def health(self) -> str:
        return self.target.run("dpkg", "--audit").out.strip()

    def refresh(self) -> None:
        self.target.run("apt-get", "update", "-o", "DPkg::Lock::Timeout=600", env=self.ENV, check=True)
        self.changed()


class Pacman(Backend):
    name = "pacman"

    def _list(self) -> dict[str, str]:
        out = self.target.run("pacman", "-Q", check=True).out
        return dict(line.split(" ", 1) for line in out.splitlines())

    @remembered
    def available(self, names: list[str]) -> set[str]:
        groups = set(self.target.run("pacman", "-Sgq").out.split())
        known = set(self.target.run("pacman", "-Slq").out.split())
        return {name for name in names if name in known or name in groups}

    @remembered
    def expand(self, names: list[str]) -> list[str]:
        """Replaces groups with their packages."""
        known = set(self.target.run("pacman", "-Slq").out.split())
        out: list[str] = []
        for name in names:
            out += [name] if name in known else self.target.run("pacman", "-Sgq", name).out.split()
        return out

    @remembered
    def preview_install(self, names: list[str]) -> Preview:
        result = self.target.run("pacman", "-S", "--needed", "--print", "--print-format", "%n %v", "--noconfirm", *names)
        if not result.ok:
            return Preview(error="\n".join((result.err or result.out).strip().splitlines()[-8:]))
        rows = [line.split(" ", 1) for line in result.out.splitlines() if re.fullmatch(r"\S+ \S+", line)]
        install = {name: version for name, version in rows}
        # --print does not ask about conflicts, and --noconfirm answers such a question with no.
        conflicts = set()
        installed = self.installed()
        if install:
            info = self.target.run("pacman", "-Si", *install).out
            for match in re.finditer(r"^Conflicts With\s*: (.*(?:\n {10,}.*)*)", info, re.M):
                conflicts |= {re.split(r"[<>=]", word)[0] for word in match[1].split()} & set(installed) - set(install)
        return Preview(install, error=f"conflicts with installed packages: {', '.join(sorted(conflicts))}" if conflicts else "")

    def install(self, names: list[str]) -> None:
        # Never `-Sy <package>`: a partial upgrade can break Arch Linux.
        result = self.target.run("pacman", "-S", "--needed", "--noconfirm", *names, stream=True)
        self.changed()
        if not result.ok:
            text = result.err + result.out
            if "404" in text or "failed retrieving" in text or "target not found" in text:
                raise Problem("pacman cannot download packages that fit the local package list. Update the whole system "
                              "first (`omarchy update` on Omarchy, `pacman -Syu` on Arch), and run this again. "
                              "t3ossimilator never does a partial upgrade.\n" + "\n".join([line for line in text.splitlines() if line.startswith(("error:", "warning:"))][-5:]))
            raise Problem("pacman failed:\n" + "\n".join(text.strip().splitlines()[-12:]))

    @remembered
    def preview_remove(self, names: list[str]) -> Preview:
        result = self.target.run("pacman", "-R", "--cascade", "--print", "--print-format", "%n", *names)
        if not result.ok:
            return Preview(error="\n".join((result.err or result.out).strip().splitlines()[-8:]))
        return Preview(remove=sorted(set(result.out.split())))

    def remove(self, names: list[str]) -> None:
        # No --cascade: the caller names every package, so nothing new can go with them.
        self.target.run("pacman", "-R", "--noconfirm", *names, check=True, stream=True)
        self.changed()

    @remembered
    def essential(self) -> set[str]:
        out = self.target.run("pacman", "-Qi", "base").out
        match = re.search(r"^Depends On\s*: (.*(?:\n {10,}.*)*)", out, re.M)
        return {"base"} | ({re.split(r"[<>=]", name)[0] for name in match[1].split()} if match else set())

    @remembered
    def orphans(self) -> list[str]:
        return sorted(self.target.run("pacman", "-Qdtq").out.split())

    @remembered
    def owner(self, path: str) -> str:
        return self.target.run("pacman", "-Qqo", path).out.strip().partition("\n")[0]

    @remembered
    def sizes(self, names: list[str]) -> dict[str, int]:
        if not names:
            return {}
        units = {"B": 1, "KiB": 1 << 10, "MiB": 1 << 20, "GiB": 1 << 30}
        out, name = {}, ""
        for line in self.target.run("pacman", "-Qi", *names).out.splitlines():
            key, _, value = line.partition(" : ")
            if key.strip() == "Name":
                name = value.strip()
            elif key.strip() == "Installed Size":
                number, unit = value.split()
                out[name] = int(float(number) * units[unit])
        return out

    def health(self) -> str:
        return self.target.run("pacman", "-Dk").err.strip()

    def refresh(self) -> None:
        """Nothing: a new package list without a full upgrade would be a partial upgrade."""


BACKENDS = {backend.name: backend for backend in (Apt, Pacman)}
