"""Reads the files that ship inside the package, also from a zipapp."""
import json
import pkgutil
import zipfile
from functools import lru_cache
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10, on Ubuntu 22.04
    from t3ossimilator.vendor import tomli as tomllib

TOMLError = tomllib.TOMLDecodeError


def read(path: str) -> bytes:
    data = pkgutil.get_data("t3ossimilator", path)
    if data is None:
        raise FileNotFoundError(path)
    return data


def payload(path: str) -> bytes:
    """A file for the PC: `t3os/...` from upstream, `own/...` from this project."""
    return read(f"payload/{path}")


@lru_cache
def data(name: str) -> dict:
    return tomllib.loads(read(f"data/{name}").decode())


@lru_cache
def lock() -> dict:
    return json.loads(read("data/upstream.lock.json"))


def distro_files() -> list[str]:
    """The names of data/distros/*.toml, in a folder or in a zipapp."""
    here = Path(__file__).parent / "data/distros"
    if here.is_dir():
        return sorted(p.name for p in here.glob("*.toml"))
    archive = __loader__.archive  # type: ignore[name-defined]
    with zipfile.ZipFile(archive) as z:
        prefix = "t3ossimilator/data/distros/"
        return sorted(n[len(prefix):] for n in z.namelist() if n.startswith(prefix) and n.endswith(".toml"))
