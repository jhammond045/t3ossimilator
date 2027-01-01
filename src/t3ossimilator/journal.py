"""What each run changed, written before each change, so that every run can be undone.

/var/lib/t3ossimilator/runs/<id>/
  plan.json       what the user approved
  journal.jsonl   one line before and one line after each change
  files/<n>       the old content of each file
  logs/           what installers said
  packages.txt    all installed packages before the run
  recover.sh      puts the old files back without Python, also from a rescue system
"""
import json
import os
import re
import shlex
import stat
import time
from pathlib import Path

from t3ossimilator.target import STATE, Problem, Target

RECOVER = """#!/bin/sh
# Puts back the files that t3ossimilator run {id} changed. It needs only a POSIX shell.
#   sh recover.sh [root of the installed system, default /]
# Use it when the system does not start: start any live USB, mount the disk, and give the mount point.
# It does not install or remove packages. packages.txt has the list from before the run.
set -eu
root=${{1:-/}}
here=$(cd "$(dirname "$0")" && pwd)
back() {{ # <saved file> <path> <mode> <uid:gid>
  echo "restore $2"
  cp "$here/files/$1" "$root$2.t3ossimilator-recover"
  chown "$4" "$root$2.t3ossimilator-recover"
  chmod "$3" "$root$2.t3ossimilator-recover"
  mv -f "$root$2.t3ossimilator-recover" "$root$2"
}}
gone() {{ echo "remove $1"; rm -f "$root$1"; }}
link() {{ echo "link $2"; rm -f "$root$2"; ln -s "$1" "$root$2"; }}
"""


class Run:
    def __init__(self, target: Target, folder: Path) -> None:
        self.target, self.folder, self.id = target, folder, folder.name

    def append(self, line: dict) -> None:
        with open(self.folder / "journal.jsonl", "a") as f:
            f.write(json.dumps({"time": now(), **line}) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def save_file(self, path: str) -> dict:
        """Keeps the file as it is now, and returns what undo needs."""
        place = self.target.path(path)
        try:
            st = os.lstat(place)
        except FileNotFoundError:
            self._recover(path, f"gone {shlex.quote(path)}")
            return {"was": "missing"}
        if stat.S_ISLNK(st.st_mode):
            self._recover(path, f"link {shlex.quote(os.readlink(place))} {shlex.quote(path)}")
            return {"was": "link", "link": os.readlink(place)}
        if not stat.S_ISREG(st.st_mode):
            raise Problem(f"{path} is not a file, so it stays as it is")
        files = self.folder / "files"
        name = str(len(list(files.iterdir())))
        with open(place, "rb") as source:
            saved = source.read()
        fd = os.open(files / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(saved)
            f.flush()
            os.fsync(f.fileno())
        mode = oct(stat.S_IMODE(st.st_mode))[2:]
        self._recover(path, f"back {name} {shlex.quote(path)} {mode} {st.st_uid}:{st.st_gid}")
        return {"was": "file", "saved": name, "mode": mode, "owner": [st.st_uid, st.st_gid]}

    def save_log(self, name: str, text: str) -> Path:
        folder = self.folder / "logs"
        folder.mkdir(mode=0o700, exist_ok=True)
        path = folder / f"{len(list(folder.iterdir())) + 1:02}-{re.sub(r'[^A-Za-z0-9.-]+', '-', name)}.log"
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            f.write(text)
        return path

    def _recover(self, path: str, line: str) -> None:
        # A second change of the same file in one run must not win over the first copy.
        if any(record.get("path") == path for record in self.records()):
            return
        with open(self.folder / "recover.sh", "a") as f:
            f.write(line + "\n")

    def records(self) -> list[dict]:
        """The changes of this run, oldest first. `done` is false for one that was cut off."""
        found: dict[int, dict] = {}
        for line in read_lines(self.folder / "journal.jsonl"):
            if line["event"] == "begin":
                found[line["n"]] = {**line, "done": False, "undone": False}
            elif line["event"] == "edits" and found:
                found[max(found)]["edits"] = line["edits"]  # of a command that failed
            elif line["event"] in ("end", "undone") and line["n"] in found:
                found[line["n"]].update(line.get("after", {}))
                found[line["n"]]["done" if line["event"] == "end" else "undone"] = True
        return list(found.values())

    @property
    def finished(self) -> bool:
        return any(line["event"] == "finished" for line in read_lines(self.folder / "journal.jsonl"))

    @property
    def plan(self) -> dict:
        try:
            return json.loads((self.folder / "plan.json").read_text())
        except (OSError, ValueError):
            return {}


class History:
    def __init__(self, target: Target) -> None:
        self.target = target
        self.folder = target.path(STATE) / "runs"

    def start(self, plan: dict, packages: dict) -> Run:
        folder = self.folder / time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        while folder.exists():
            time.sleep(0.2)
            folder = self.folder / time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        old = os.umask(0o077)  # saved files can be private
        try:
            (folder / "files").mkdir(parents=True)
            (folder / "plan.json").write_text(json.dumps(plan, indent=1))
            (folder / "packages.txt").write_text("".join(f"{n} {v}\n" for n, v in sorted(packages.items())))
            (folder / "recover.sh").write_text(RECOVER.format(id=folder.name))
            (folder / "journal.jsonl").touch()
        finally:
            os.umask(old)
        return Run(self.target, folder)

    def runs(self) -> list[Run]:
        try:
            return [Run(self.target, f) for f in sorted(self.folder.iterdir()) if (f / "journal.jsonl").exists()]
        except FileNotFoundError:
            return []
        except PermissionError:
            raise Problem("cannot read the history of earlier runs. Run this as root") from None

    def get(self, name: str) -> Run:
        for run in self.runs():
            if run.id == name:
                return run
        raise Problem(f"there is no run {name!r}. `t3ossimilator status` lists them")

    def active(self) -> list[dict]:
        """Every change that still counts, oldest first."""
        return [r for run in self.runs() for r in run.records() if not r["undone"]]

    def managed(self) -> dict[str, str]:
        """path -> hash of the content that this program wrote last."""
        return {r["path"]: r["sha256"] for r in self.active() if r["kind"] == "file" and r["done"]}


def read_lines(path: Path) -> list[dict]:
    lines = []
    with open(path) as f:
        for text in f:
            try:
                lines.append(json.loads(text))
            except ValueError:  # a power cut can leave half a line
                continue
    return lines


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
