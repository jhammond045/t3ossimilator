"""Optional slimming: finds what seems unused, shows everything that would go, and removes only
what the owner approved by name. Protected packages can never go, whatever anybody approves.
"""
import os
import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

from t3ossimilator.actions import Action, Context, File, Remove, Unit
from t3ossimilator.distros import Distro
from t3ossimilator.facts import login_screen
from t3ossimilator.resources import data, payload
from t3ossimilator.target import Problem, Target

# Programs that people use to reach a PC. The package of a running one is protected.
REMOTE = {"sshd", "dropbear", "tailscaled", "cloudflared", "zerotier-one", "netbird", "wireguard", "openvpn", "xrdp", "rustdesk", "anydesk",
          "teamviewerd", "cockpit-ws", "x11vnc", "wayvnc", "gnome-remote-desktop-daemon", "krfb", "mosh-server", "ngrok", "headscale", "nebula", "sunshine"}
NETWORK = {"NetworkManager", "systemd-networkd", "iwd", "wpa_supplicant", "dhcpcd", "dhclient", "connmand", "systemd-resolved", "dnsmasq", "unbound"}
PROTECTED_UNITS = ("ssh*", "tailscaled*", "NetworkManager*", "systemd-*", "dbus*", "networking*", "iwd*", "wpa_supplicant*", "dhcpcd*", "display-manager*",
                   "getty*", "polkit*", "docker*", "containerd*", "libvirt*", "t3*", "cloudflared*", "netbird*", "zerotier*", "wg-quick*", "openvpn*", "user@*")


@dataclass
class Candidate:
    id: str
    title: str
    why: str
    packages: list
    goes: list  # with everything that depends on them
    size: int = 0
    signs: list = field(default_factory=list)  # of use
    blocked: str = ""  # why it cannot go


@dataclass
class Service:
    id: str
    units: list
    why: str
    signs: list


def processes() -> dict[str, str]:
    """name -> program, for every process that this user can see."""
    found = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
            found[name] = os.readlink(f"/proc/{pid}/exe")
        except OSError:
            found.setdefault(locals().get("name", ""), "")
    return found


def ancestors() -> list[str]:
    """The programs that this command runs in: the shell, the terminal, the SSH server."""
    out, pid = [], os.getppid()
    while pid > 1:
        try:
            out.append(os.readlink(f"/proc/{pid}/exe"))
        except OSError:
            pass
        try:
            with open(f"/proc/{pid}/stat") as f:
                pid = int(f.read().rsplit(")", 1)[1].split()[1])
        except OSError:
            break
    return out


def protected(ctx: Context, distro: Distro, wanted: "set[str] | None" = None) -> dict[str, str]:
    """package -> why it must stay. `wanted` are the packages of the chosen modules."""
    installed = ctx.packages.installed()
    out = {n: "every system needs it" for n in ctx.packages.essential() if n in installed}
    for name in installed:
        if any(fnmatchcase(name, pattern) for pattern in distro.protected):
            out[name] = "the system or the access to it needs it"
    out.update({n: "a chosen module uses it" for n in wanted or () if n in installed})
    for owner, why in in_use(ctx).items():
        out.setdefault(owner, why)
    return out


def in_use(ctx: Context) -> dict[str, str]:
    """package -> why: what people log in with, and what the network and remote access run on now."""
    out: dict[str, str] = {}
    # Only of people and root. A package can add an account of its own with a shell, as git on Arch does.
    shells = {user.shell for user in ctx.target.users()} | set(re.findall(r"^root:.*:(.*)$", ctx.target.text("/etc/passwd"), re.M))
    programs = {s: "a login shell" for s in shells if s.startswith("/") and ctx.target.exists(s) and not s.endswith(("nologin", "false", "sync"))}
    if unit := login_screen(ctx.target):
        programs[unit] = "the login screen"
    if not ctx.target.offline:
        for name, exe in processes().items():
            if name in REMOTE and exe:
                programs[exe] = "remote access that runs now"
            elif name in NETWORK and exe:
                programs[exe] = "the network uses it now"
        programs.update({exe: "this command runs in it" for exe in ancestors()})
    for path, why in programs.items():
        if owner := ctx.packages.owner(path.removesuffix(" (deleted)")):
            out.setdefault(owner, why)
    return out


def signs(target: Target, facts: dict, names: list) -> list[str]:
    """Which of the signs of use are true, in words."""
    out = []
    for name in names:
        if name == "desktop" and facts.get("desktop"):
            out.append("this PC has a desktop")
        elif name == "bluetooth" and target.glob("/var/lib/bluetooth/*/*/info"):
            out.append("Bluetooth devices are paired")
        elif name == "printers" and re.search(r"^<(Default)?Printer ", target.text("/etc/cups/printers.conf"), re.M):
            out.append("a printer is set up")
        elif name == "modem" and Target().glob("/sys/class/net/ww*"):
            out.append("there is a modem")
        elif name == "multipath" and target.text("/etc/multipath/wwids").count("\n/") > 0:
            out.append("there are multipath disks")
        elif name == "iscsi" and target.glob("/etc/iscsi/nodes/*/*"):
            out.append("there are iSCSI disks")
        elif name == "snaps" and (found := snaps(target)):
            out.append("snaps are installed: " + ", ".join(found))
    return out


def snaps(target: Target) -> list[str]:
    base = re.compile(r"(snapd|bare|core\d*|lxd-installer|gnome-.*|gtk-common-themes|mesa-.*)_\d+\.snap")
    return sorted({p.rsplit("/", 1)[1].split("_")[0] for p in target.glob("/var/lib/snapd/snaps/*.snap") if not base.fullmatch(p.rsplit("/", 1)[1])})


def candidates(ctx: Context, distro: Distro, facts: dict, wanted: set) -> list[Candidate]:
    installed, keep, out = ctx.packages.installed(), protected(ctx, distro, wanted), []
    for spec in data("slim.toml")["candidate"]:
        if spec.get("orphans"):
            found = [n for n in ctx.packages.orphans() if n not in keep]
        else:
            found = sorted(n for n in installed for pattern in spec.get(distro.family, []) if fnmatchcase(n, pattern))
        if not found:
            continue
        preview = ctx.packages.preview_remove(found)
        blocked = preview.error or "; ".join(f"{n} must stay: {keep[n]}" for n in preview.remove if n in keep)
        sign = signs(ctx.target, facts, spec.get("keep_if", []))
        if "snaps" in spec.get("keep_if", []) and snaps(ctx.target):
            blocked = blocked or sign[0] + ". Their data would go too. Remove them first with `snap remove`"
        out.append(Candidate(spec["id"], spec["title"], spec["why"], found, preview.remove,
                             sum(ctx.packages.sizes(preview.remove).values()), sign, blocked))
    return out


def services(ctx: Context, facts: dict) -> list[Service]:
    out = []
    for spec in data("slim.toml")["service"]:
        on = [u for u in spec["units"] if ctx.target.run("systemctl", "is-enabled", u).out.strip() == "enabled"]
        if on:
            out.append(Service(spec["id"], on, spec["why"], signs(ctx.target, facts, spec.get("keep_if", []))))
    return out


def build(ctx: Context, distro: Distro, facts: dict, config, wanted: set) -> tuple[list[Action], list[str]]:
    """The actions for the slim part of the config, and the packages that still need an approval."""
    actions: list[Action] = []
    missing: list[str] = []
    if config.slim:
        known = {c.id: c for c in candidates(ctx, distro, facts, wanted)}
        every = {spec["id"] for spec in data("slim.toml")["candidate"]}
        names: set[str] = set()
        for item in config.slim:
            if item in known:
                if known[item].blocked:
                    raise Problem(f"slim: {item} cannot go. {known[item].blocked}")
                names |= set(known[item].packages)
            elif item in ctx.packages.installed():
                names.add(item)
            elif item not in every and not re.fullmatch(r"[a-z0-9@._+-]+", item):
                raise Problem(f"slim: {item!r} is not a candidate and not a package")
        if names:
            preview = ctx.packages.preview_remove(sorted(names))
            if preview.error:
                raise Problem(f"slim: the package manager refuses: {preview.error}")
            keep = protected(ctx, distro, wanted)
            if bad := [f"{n} ({keep[n]})" for n in preview.remove if n in keep]:
                raise Problem("slim: this would remove protected packages: " + ", ".join(bad))
            missing = [n for n in preview.remove if n not in config.approve_removals]
            actions.append(Remove(id="packages", names=preview.remove))
        if distro.family == "apt" and "snapd" in config.slim:
            actions.append(File(id="no-snapd", path="/etc/apt/preferences.d/no-snapd", content=payload("t3os/etc/apt/preferences.d/no-snapd"),
                                why="No package brings snap back"))
    units = {spec["id"]: spec["units"] for spec in data("slim.toml")["service"]}
    for item in config.slim_services:
        names = units.get(item, [item if "." in item else f"{item}.service"])
        if bad := [n for n in names if any(fnmatchcase(n, pattern) for pattern in PROTECTED_UNITS)]:
            raise Problem(f"slim: {' '.join(bad)} is protected")
        there = [n for n in names if ctx.target.run("systemctl", "is-enabled", n).out.strip() not in ("", "not-found")]
        if there:
            actions.append(Unit(id=f"service-{item}", names=there, want="disabled"))
    return actions, missing
