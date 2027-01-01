#!/usr/bin/env python3
"""Builds dist/: the program as one file, a Debian package, an Arch package source, and checksums.

The same commit gives the same bytes: fixed order, modes and times. Needs only Python.
  tools/build.py [--out DIR]
"""
import argparse
import gzip
import hashlib
import io
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "src/t3ossimilator/__init__.py").read_text())[1]
DOCS = ["README.md", "LICENSE", "THIRD_PARTY.md", "CHANGELOG.md", "SECURITY.md"]


def epoch() -> int:
    """The time in every archive: SOURCE_DATE_EPOCH, or the time of the last commit."""
    if value := os.environ.get("SOURCE_DATE_EPOCH"):
        return int(value)
    done = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%ct"], capture_output=True, text=True)
    return int(done.stdout.strip() or 1767225600)


def sources() -> list[Path]:
    return sorted(p for p in (ROOT / "src/t3ossimilator").rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def zipapp() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        def add(name: str, data: bytes) -> None:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.external_attr, info.compress_type, info.create_system = 0o644 << 16, zipfile.ZIP_DEFLATED, 3
            z.writestr(info, data)
        add("__main__.py", b"import sys\n\nif sys.version_info < (3, 10):\n    sys.exit('t3ossimilator needs Python 3.10 or newer')\n"
                           b"from t3ossimilator.cli import main\n\nsys.exit(main())\n")
        for name in ("LICENSE", "THIRD_PARTY.md"):
            add(name, (ROOT / name).read_bytes())
        for path in sources():
            add(str(path.relative_to(ROOT / "src")), path.read_bytes())
    return b"#!/usr/bin/env python3\n" + out.getvalue()


def tar(files: dict, when: int, prefix: str = "") -> bytes:
    """files: path -> (content, mode). Adds the folders."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.GNU_FORMAT) as t:
        folders = sorted({str(parent) for name in files for parent in Path(name).parents if str(parent) != "."})
        for name in folders:
            info = tarfile.TarInfo(f"{prefix}{name}/")
            info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, when
            info.uname = info.gname = "root"
            t.addfile(info)
        for name, (data, mode) in sorted(files.items()):
            info = tarfile.TarInfo(prefix + name)
            info.size, info.mode, info.mtime = len(data), mode, when
            info.uname = info.gname = "root"
            t.addfile(info, io.BytesIO(data))
    return gzip.compress(out.getvalue(), 9, mtime=when)


def deb(program: bytes, when: int) -> bytes:
    docs = {f"usr/share/doc/t3ossimilator/{n}": ((ROOT / n).read_bytes(), 0o644) for n in DOCS if n != "CHANGELOG.md"}
    docs["usr/share/doc/t3ossimilator/changelog.gz"] = (gzip.compress((ROOT / "CHANGELOG.md").read_bytes(), 9, mtime=when), 0o644)
    docs["usr/share/doc/t3ossimilator/copyright"] = ((ROOT / "packaging/debian-copyright").read_bytes(), 0o644)
    files = {"usr/bin/t3ossimilator": (program, 0o755), **docs}
    size = sum(len(data) for data, _ in files.values()) // 1024
    control = (ROOT / "packaging/debian-control").read_text().format(version=VERSION, size=size)
    sums = "".join(f"{hashlib.md5(data).hexdigest()}  {name}\n" for name, (data, _) in sorted(files.items()))
    members = [("debian-binary", b"2.0\n"), ("control.tar.gz", tar({"control": (control.encode(), 0o644), "md5sums": (sums.encode(), 0o644)}, when, "./")),
               ("data.tar.gz", tar(files, when, "./"))]
    out = b"!<arch>\n"
    for name, data in members:
        out += f"{name:<16}{when:<12}{0:<6}{0:<6}{'100644':<8}{len(data):<10}`\n".encode() + data + (b"\n" if len(data) % 2 else b"")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    when, program = epoch(), zipapp()
    made = {"t3ossimilator": program}
    if (ROOT / "packaging/debian-control").exists():
        made[f"t3ossimilator_{VERSION}_all.deb"] = deb(program, when)
    if (ROOT / "packaging/PKGBUILD").exists():
        pkgbuild = (ROOT / "packaging/PKGBUILD").read_text().replace("@VERSION@", VERSION).replace("@SHA256@", hashlib.sha256(program).hexdigest())
        made["PKGBUILD"] = pkgbuild.encode()
    for name, data in made.items():
        (out / name).write_bytes(data)
    (out / "t3ossimilator").chmod(0o755)
    images = sorted(p for p in out.glob("*.iso"))
    lines = [f"{hashlib.sha256(data).hexdigest()}  {name}" for name, data in sorted(made.items())]
    for image in images:
        digest = hashlib.sha256()
        with open(image, "rb") as f:
            while block := f.read(1 << 20):
                digest.update(block)
        lines.append(f"{digest.hexdigest()}  {image.name}")
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
