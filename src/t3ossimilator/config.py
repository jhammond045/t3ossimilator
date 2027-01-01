"""/etc/t3ossimilator/config.toml: what this PC should be. The same file gives the same result."""
import json
from dataclasses import asdict, dataclass, field

from t3ossimilator.resources import TOMLError, tomllib
from t3ossimilator.target import Problem

PATH = "/etc/t3ossimilator/config.toml"
PRESETS = ("none", "minimal", "standard", "full")
OPTIONS: dict[str, dict] = {  # module -> option -> default
    "base-tools": {"extra": [], "skip": []},
    "screens": {"share_on_tailnet": False, "memory_max": "6G"},
    "t3code": {"lan": False, "channel": "stable"},
    "firewall": {"tcp": [], "udp": [41641], "trusted": []},
    "swap": {"size_gib": 8},
    "awake": {"keep_lid": False},
}


@dataclass
class Config:
    user: str = ""
    preset: str = "standard"
    enable: list = field(default_factory=list)
    disable: list = field(default_factory=list)
    approve: list = field(default_factory=list)
    options: dict = field(default_factory=dict)
    slim: list = field(default_factory=list)  # ids of data/slim.toml, or package names
    slim_services: list = field(default_factory=list)
    approve_removals: list = field(default_factory=list)  # every package that may go, by name

    def option(self, module: str, name: str):
        return self.options.get(module, {}).get(name, OPTIONS[module][name])

    def check(self, modules: dict, risks: dict) -> None:
        def known(what: str, names, every) -> None:
            if wrong := [n for n in names if n not in every]:
                raise Problem(f"config: unknown {what} {', '.join(map(repr, wrong))}. Known: {', '.join(every)}")
        known("preset", [self.preset], PRESETS)
        known("module", self.enable + self.disable, modules)
        known("approval", self.approve, risks)
        known("options for module", self.options, OPTIONS)
        for module, values in self.options.items():
            known(f"option of {module}", values, OPTIONS[module])
            for name, value in values.items():
                if type(value) is not type(OPTIONS[module][name]):
                    raise Problem(f"config: options.{module}.{name} must be a {type(OPTIONS[module][name]).__name__}")
        if both := set(self.enable) & set(self.disable):
            raise Problem(f"config: {', '.join(both)} is in enable and in disable")


def parse(text: str, where: str = PATH) -> Config:
    try:
        raw = tomllib.loads(text)
    except TOMLError as error:
        raise Problem(f"{where}: {error}") from None
    if raw.pop("version", 1) != 1:
        raise Problem(f"{where}: this version of t3ossimilator reads only `version = 1`")
    slim = raw.pop("slim", {})
    if not isinstance(slim, dict):
        raise Problem(f"{where}: slim must be a table: [slim]")
    fields = {"user": str, "preset": str, "enable": list, "disable": list, "approve": list, "options": dict}
    for key, value in raw.items():
        if key not in fields:
            raise Problem(f"{where}: unknown setting {key!r}. Known: version, {', '.join(fields)}, slim")
        if not isinstance(value, fields[key]):
            raise Problem(f"{where}: {key} must be a {fields[key].__name__}")
    names = {"remove": "slim", "disable_services": "slim_services", "approve_removals": "approve_removals"}
    for key, value in slim.items():
        if key not in names or not isinstance(value, list):
            raise Problem(f"{where}: slim.{key} is unknown or not a list. Known: {', '.join(names)}")
    return Config(**raw, **{names[k]: v for k, v in slim.items()})


def render(config: Config) -> str:
    """The config as TOML, for a file that people read and edit."""
    def value(v) -> str:
        return json.dumps(v, ensure_ascii=False)  # the same as TOML for strings, numbers, booleans and lists
    lines = ["# t3ossimilator: what this PC should be. See docs/CONFIG.md.",
             "#   sudo t3ossimilator plan     what would change", "#   sudo t3ossimilator apply    change it", "version = 1", ""]
    data = asdict(config)
    for key, note in (("user", "the account that agents run as"), ("preset", "none, minimal, standard or full"),
                      ("enable", "modules on top of the preset"), ("disable", "modules to leave out"),
                      ("approve", "risks that you accept. `t3ossimilator modules` explains each one")):
        lines += [f"# {note}", f"{key} = {value(data[key])}"]
    for module, values in sorted(config.options.items()):
        if values:
            lines += ["", f"[options.{module}]", *(f"{k} = {value(v)}" for k, v in values.items())]
    lines += ["", "[slim]", "# candidates of `t3ossimilator slim`, or package names", f"remove = {value(config.slim)}",
              f"disable_services = {value(config.slim_services)}",
              "# every package that may go, with all that depend on it", f"approve_removals = {value(config.approve_removals)}", ""]
    return "\n".join(lines)
