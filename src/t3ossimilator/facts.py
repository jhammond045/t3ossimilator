"""What is true on this PC now. Reads only."""
import os
import re
from pathlib import Path

from t3ossimilator.target import Target


def gather(target: Target) -> dict:
    release = target.text("/etc/os-release") or target.text("/usr/lib/os-release")
    codename = re.search(r'^VERSION_CODENAME="?([^"\n]*)', release, re.M)
    facts = {
        "hostname": target.text("/etc/hostname").strip() or "unknown",
        "codename": codename[1] if codename else "",
        "is_t3os": target.exists("/var/lib/t3os/history.jsonl") or target.exists("/var/lib/t3box/done"),
        "desktop": bool(login_screen(target)),
        "root_fs": root_fs(target),
        "has_swap": len(target.text("/proc/swaps").splitlines()) > 1 or bool(re.search(r"^[^#\s]\S*\s+\S+\s+swap\s", target.text("/etc/fstab"), re.M)),
        "ssh_ports": ssh_ports(target),
        "firewall": firewall(target),
        "snapper": target.exists("/etc/snapper/configs/root") and target.has("snapper"),
        "memory_gib": round(int(re.search(r"MemTotal:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) / (1 << 20), 1),
        "virtual": Target().run("systemd-detect-virt").out.strip() or "none",
        "remote_session": bool(os.environ.get("SSH_CONNECTION")),
    }
    stats = os.statvfs(target.path("/"))
    facts["free_gib"] = round(stats.f_bavail * stats.f_frsize / (1 << 30), 1)
    return facts


def login_screen(target: Target) -> str:
    """The unit file of the login screen, or "". Most are display-manager.service, and the small ones are not."""
    link = "/etc/systemd/system/display-manager.service"
    if target.exists(link):
        place = target.path(link)
        return os.readlink(place) if place.is_symlink() else link
    for name in ("greetd", "sddm", "gdm", "gdm3", "lightdm", "lxdm", "ly", "ly@*", "lemurs", "emptty"):
        for wanted in target.glob(f"/etc/systemd/system/*.wants/{name}.service"):
            return os.readlink(target.path(wanted))
    return ""


def root_fs(target: Target) -> str:
    result = Target().run("findmnt", "-nro", "FSTYPE", "--target", str(target.root))
    return (result.out.split() or ["unknown"])[0]


def ssh_ports(target: Target) -> list[int]:
    """Every port where sshd can listen. The firewall must leave all of them open."""
    texts = [target.text(p) for p in ["/etc/ssh/sshd_config", *target.glob("/etc/ssh/sshd_config.d/*.conf")]]
    ports = {int(p) for text in texts for p in re.findall(r"^\s*Port\s+(\d+)", text, re.M | re.I)}
    ports |= {int(p) for text in texts for p in re.findall(r"^\s*ListenAddress\s+\S+:(\d+)\s*$", text, re.M | re.I)}
    for path in target.glob("/etc/systemd/system/ssh*.socket.d/*.conf") + target.glob("/etc/systemd/system/ssh*.socket"):
        ports |= {int(p) for p in re.findall(r"^\s*ListenStream\s*=\s*(?:\S*:)?(\d+)\s*$", target.text(path), re.M)}
    if not target.offline:
        for line in target.run("ss", "-Htlnp").out.splitlines():  # names of processes only as root
            if "sshd" in line and (match := re.search(r":(\d+)\s", line)):
                ports.add(int(match[1]))
        connection = os.environ.get("SSH_CONNECTION", "").split()
        if len(connection) == 4:
            ports.add(int(connection[3]))
    return sorted(ports or {22})


def firewall(target: Target) -> str:
    """The name of a firewall that is already there, or ""."""
    if re.search(r"^ENABLED=yes", target.text("/etc/ufw/ufw.conf"), re.M):
        return "ufw"
    for name in ("firewalld", "nftables", "iptables", "netfilter-persistent", "shorewall"):
        if target.glob(f"/etc/systemd/system/*.wants/{name}.service"):
            return name
    if not target.offline and os.geteuid() == 0:
        ruleset = target.run("nft", "list", "ruleset").out
        table = ""
        for line in ruleset.splitlines():
            if match := re.match(r"table (\S+ \S+)", line):
                table = match[1]
            if "hook input" in line and "policy drop" in line and table != "inet t3os":
                return f"nftables rules ({table})"
    return ""
