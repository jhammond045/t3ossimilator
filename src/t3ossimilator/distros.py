"""Which distribution this is, and what t3os things are called there.

Each distribution is one file in data/distros/. `/etc/t3ossimilator/distros.d/*.toml` can add
or replace some, so a new one needs no change of this program.
"""
from dataclasses import dataclass, field

from t3ossimilator.packages import BACKENDS
from t3ossimilator.resources import TOMLError, data, distro_files, tomllib
from t3ossimilator.target import Problem, Target


@dataclass
class Distro:
    id: str
    name: str
    family: str
    tested: list = field(default_factory=list)
    packages: dict = field(default_factory=dict)  # group -> package names
    settings: dict = field(default_factory=dict)
    protected: list = field(default_factory=list)  # name patterns that slimming never touches
    version: str = ""
    notes: list = field(default_factory=list)

    def group(self, name: str) -> list[str]:
        return self.packages.get(name, [])


def os_release(target: Target) -> dict[str, str]:
    text = target.text("/etc/os-release") or target.text("/usr/lib/os-release")
    pairs = (line.partition("=") for line in text.splitlines() if "=" in line and not line.startswith("#"))
    return {key: value.strip().strip("\"'") for key, _, value in pairs}


def definitions(target: Target) -> dict[str, dict]:
    found = {name.removesuffix(".toml"): data(f"distros/{name}") for name in distro_files()}
    for path in target.glob("/etc/t3ossimilator/distros.d/*.toml"):
        try:
            found[path.rsplit("/", 1)[1].removesuffix(".toml")] = tomllib.loads(target.text(path))
        except TOMLError as error:
            raise Problem(f"{path}: {error}") from None
    return found


def resolve(name: str, every: dict[str, dict]) -> dict:
    """A definition with everything that it inherits."""
    own = every[name]
    if "inherits" not in own:
        return own
    base = resolve(own["inherits"], every)
    out = {**base, **own}
    for table in ("packages", "settings"):
        out[table] = {**base.get(table, {}), **own.get(table, {})}
    out["protected"] = base.get("protected", []) + own.get("protected", [])
    return out


def detect(target: Target) -> Distro:
    release = os_release(target)
    every = definitions(target)
    ids = [release.get("ID", ""), *release.get("ID_LIKE", "").split()]
    name = next((i for i in ids if i in every), None)
    if name is None:
        raise Problem(f"{release.get('PRETTY_NAME') or 'this system'} is not supported. Supported: {', '.join(sorted(every))} "
                      "and systems based on them. docs/EXTENDING.md says how to add one")
    spec = resolve(name, every)
    if spec["family"] not in BACKENDS:
        raise Problem(f"{name}: there is no package backend {spec['family']!r}")
    version = release.get("VERSION_ID", "rolling")
    packages = dict(spec.get("packages", {}))
    packages.update(spec.get("versions", {}).get(version, {}).get("packages", {}))
    notes = list(spec.get("notes", []))
    if ids[0] != name:
        notes.append(f"{release.get('PRETTY_NAME')} is handled as {spec['name']}. Nobody tested this combination.")
    elif spec.get("tested") and version not in spec["tested"] and "rolling" not in spec["tested"]:
        notes.append(f"{spec['name']} {version} is not one of the tested versions ({', '.join(spec['tested'])}).")
    return Distro(name, spec["name"], spec["family"], spec.get("tested", []), packages, spec.get("settings", {}),
                  spec.get("protected", []), version, notes)
