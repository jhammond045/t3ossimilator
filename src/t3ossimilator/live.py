"""The live USB: finds the installed systems of a PC, mounts the chosen one, and refits it.

The rules that keep the other data safe:
  - It looks with read-only mounts that do not even replay a journal.
  - It never formats, partitions, resizes, checks or repairs a disk. It has no code for that.
  - It changes one system, that the owner names by typing its host name.
  - A hibernated or damaged system is refused: a write would destroy its data.
"""
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from t3ossimilator import guided, ui
from t3ossimilator.config import Config
from t3ossimilator.target import Problem, Target

LOOK = Path("/run/t3ossimilator/look")
MOUNT = Path("/run/t3ossimilator/target")
OWN = Path("/run/t3ossimilator/own")  # files that the target sees in place of its own
SYSTEMS = {"ext4": "ro,noload", "ext3": "ro,noload", "ext2": "ro", "xfs": "ro,norecovery", "btrfs": "ro,rescue=nologreplay", "f2fs": "ro,disable_roll_forward"}
NEEDED = ("/boot", "/boot/efi", "/efi", "/usr", "/var", "/var/lib", "/var/log", "/var/cache", "/opt", "/home", "/root", "/srv", "/etc", "/usr/local")
MARK = "# t3ossimilator live USB: no service starts while the system is mounted here"


def sh(*argv: str, check: bool = False, **options) -> subprocess.CompletedProcess:
    done = subprocess.run(argv, capture_output=True, text=True, errors="replace", **options)
    if check and done.returncode:
        raise Problem(f"`{' '.join(argv)}` failed: {(done.stderr or done.stdout).strip()}")
    return done


@dataclass
class System:
    """One installed system."""
    device: str
    fs: str
    uuid: str
    subvolume: str
    name: str
    hostname: str
    users: list
    disk: str
    size: str
    last_used: str
    supported: bool
    blocked: str = ""
    notes: list = field(default_factory=list)

    @property
    def id(self) -> str:
        return self.uuid + (f":{self.subvolume}" if self.subvolume else "")


# -------------------------------------------------------------------- look
def block_devices() -> list[dict]:
    """Every block device once, with the disks below it."""
    tree = json.loads(sh("lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,FSTYPE,SIZE,UUID,MODEL,SERIAL,TRAN,MOUNTPOINTS", check=True).stdout)
    found: dict[str, dict] = {}

    def walk(node: dict, disks: list) -> None:
        below = disks + [node] if not disks else disks
        row = found.setdefault(node["path"], {**node, "disks": []})
        row["disks"] += [d for d in below if d not in row["disks"]]
        for child in node.get("children", []):
            walk(child, below)
    for node in tree["blockdevices"]:
        walk(node, [])
    return list(found.values())


def own_disks() -> set[str]:
    """The disks that this live system runs from."""
    found = set()
    for place in ("/run/live/medium", "/run/live/persistence", "/"):
        source = sh("findmnt", "-nvo", "SOURCE", "--mountpoint", place).stdout.strip()
        if source.startswith("/dev/"):
            found |= {line.strip() for line in sh("lsblk", "-nspo", "PATH", source).stdout.splitlines()}
    return found


def unlock(devices: list[dict], password_file: str = "") -> bool:
    """Opens encrypted disks with the owner's passphrase. True when one was opened."""
    opened = False
    for d in devices:
        if d["fstype"] != "crypto_LUKS" or sh("lsblk", "-nro", "TYPE", d["path"]).stdout.split().count("crypt"):
            continue
        name = f"luks-{d['uuid']}"  # the name that the system itself often uses
        if password_file:
            opened |= sh("cryptsetup", "open", "--key-file", password_file, d["path"], name).returncode == 0
            continue
        print(f"\n{d['path']} ({ui.size(int(d['size'] or 0))}) is encrypted.")
        while ui.yes("  Unlock it, to look for a system inside?"):
            if subprocess.run(["cryptsetup", "open", "--tries", "1", d["path"], name]).returncode == 0:
                opened = True
                break
    return opened


def activate() -> None:
    """LVM and RAID. Both only read the disks; RAID starts read-only."""
    if sh("sh", "-c", "command -v mdadm").returncode == 0:
        sh("mdadm", "--assemble", "--scan", "--readonly")
    sh("vgchange", "-ay", "--sysinit")
    sh("udevadm", "settle", "--timeout=15")


def mount(device: str, place: Path, options: str, fs: str = "") -> None:
    place.mkdir(parents=True, exist_ok=True)
    sh("mount", *(["-t", fs] if fs else []), "-o", options, device, str(place), check=True)


def unmount(place: Path) -> None:
    for attempt in range(10):
        if sh("mountpoint", "-q", str(place)).returncode:
            return
        if sh("umount", "-R", str(place)).returncode == 0:
            return
        time.sleep(0.5)
    raise Problem(f"{place} is still in use, so it is still mounted. Shut down normally, and do not pull the USB stick first")


def roots(place: Path, fs: str) -> list[str]:
    """The folders of a file system that hold a system: "" or Btrfs subvolumes. Snapshots do not count."""
    def is_root(p: Path) -> bool:
        return (os.path.lexists(p / "etc/os-release") or os.path.lexists(p / "usr/lib/os-release")) and (p / "etc/passwd").exists()
    if fs != "btrfs":
        return [""] if is_root(place) else []
    found = []
    for line in sh("btrfs", "subvolume", "list", str(place)).stdout.splitlines():
        path = line.partition(" path ")[2]
        if path and not re.search(r"(^|/)\.?snapshots?(/|$)|timeshift|docker|containers|machines", path, re.I) and is_root(place / path):
            found.append(path)
    # A copy with another name still says in its fstab which subvolume the system really starts from.
    def copied(path: str) -> bool:
        home = named_root(fstab(Target(str(place / path)).text("/etc/fstab")))
        return bool(home) and home != path and home in found
    return [p for p in found if not copied(p)] or ([""] if is_root(place) else [])


def named_root(rows: list[dict]) -> str:
    """The subvolume that fstab mounts as /, or ""."""
    return next((o[len("subvol="):].strip("/") for r in rows if r["place"] == "/" for o in r["options"] if o.startswith("subvol=")), "")


def describe(d: dict, subvolume: str, place: Path) -> System:
    target = Target(str(place))
    from t3ossimilator.distros import detect, os_release
    release = os_release(target)
    hostname = target.text("/etc/hostname").strip() or "localhost"
    used = [os.stat(p).st_mtime for p in (place / "var/log/wtmp", place / "var/log/journal", place / "etc/passwd") if p.exists()]
    disk = " + ".join(f"{x['path']} {(x.get('model') or 'disk').strip()} {ui.size(int(x['size'] or 0))} {x.get('tran') or ''}".strip() for x in d["disks"])
    system = System(d["path"], d["fstype"], d["uuid"], subvolume, release.get("PRETTY_NAME", "unknown Linux"), hostname,
                    [u.name for u in target.users()], disk, ui.size(int(d["size"] or 0)),
                    time.strftime("%Y-%m-%d", time.localtime(max(used))) if used else "unknown", True)
    try:
        distro = detect(target)
        system.notes += distro.notes
    except Problem as problem:
        system.supported, system.blocked = False, str(problem)
    if target.exists("/var/lib/t3os/history.jsonl"):
        system.supported, system.blocked = False, "it is already t3os"
    if system.supported and not system.users:
        system.supported, system.blocked = False, "it has no normal user account"
    return system


def hibernated(devices: list[dict], *places: Path) -> str:
    """A hibernated system has its disks still open in the saved memory. Writing to them destroys data."""
    if any(d["fstype"] == "swsuspend" for d in devices):
        return "a swap partition of this PC holds a hibernated system. Start that system and shut it down normally first"
    for place, name in ((p, n) for p in places for n in ("swapfile", "swap.img", "swap/swapfile", "@swap/swapfile", "var/swap")):
        try:
            with open(place / name, "rb") as f:
                f.seek(4086)
                if f.read(9) in (b"S1SUSPEND", b"S2SUSPEND"):
                    return f"/{name} holds a hibernated system. Start that system and shut it down normally first"
        except OSError:
            continue
    return ""


def unclean(d: dict) -> str:
    """Why this file system must not be written now, or ""."""
    if d["fstype"] in ("ext4", "ext3", "ext2"):
        state = re.search(r"^Filesystem state:\s*(.*)$", sh("dumpe2fs", "-h", d["path"]).stdout, re.M)
        if state and "error" in state[1]:
            return "the file system has errors. Repair it with fsck first. This program does not repair disks"
    return ""


def scan() -> list[System]:
    """The installed systems. Only reads."""
    mine, devices, found = own_disks(), block_devices(), []
    for d in devices:
        if d["fstype"] not in SYSTEMS or d["path"] in mine or any(m for m in d["mountpoints"] if m) or not d["uuid"]:
            continue
        try:
            mount(d["path"], LOOK, SYSTEMS[d["fstype"]] + (",subvolid=5" if d["fstype"] == "btrfs" else ""), d["fstype"])
        except Problem as problem:
            print(ui.paint(f"  {d['path']} cannot be read: {problem}", "yellow"), file=sys.stderr)
            continue
        try:
            for subvolume in roots(LOOK, d["fstype"]):
                system = describe(d, subvolume, LOOK / subvolume)
                system.blocked = system.blocked or hibernated(devices, LOOK / subvolume, LOOK) or unclean(d)
                found.append(system)
        finally:
            unmount(LOOK)
    return found


# -------------------------------------------------------------------- mount
def fstab(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 3 and not fields[0].startswith("#"):
            rows.append({"source": fields[0], "place": fields[1].replace("\\040", " "), "fs": fields[2], "options": (fields[3] if len(fields) > 3 else "defaults").split(",")})
    return rows


def find_source(source: str) -> str:
    """The device of an fstab source, or "" when it is not in this PC."""
    if source.startswith("/dev/mapper/") and not os.path.exists(source):
        return ""  # an encrypted disk that has another name here: the caller reports it
    if source.startswith("/dev/"):
        # Names such as /dev/sda2 can mean another disk here than in the installed system.
        return source if source.startswith(("/dev/mapper/", "/dev/disk/", "/dev/vg")) or source.count("/") > 2 else ""
    return sh("blkid", "-l", "-o", "device", "-t", source.replace('"', "")).stdout.strip() if "=" in source else ""


class Mounted:
    """The chosen system, mounted for changes. Everything is undone at the end, also after an error."""

    def __init__(self, system: System) -> None:
        self.system = system

    def __enter__(self) -> Target:
        try:
            return self.mount()
        except BaseException:
            self.close()
            raise

    def mount(self) -> Target:
        s = self.system
        again = {d["path"]: d for d in block_devices()}.get(s.device)
        if not again or again["uuid"] != s.uuid:
            raise Problem(f"{s.device} is not the same disk any more. Start again")
        mount(s.device, MOUNT, "rw,noatime" + (f",subvol=/{s.subvolume}" if s.fs == "btrfs" and s.subvolume else ""), s.fs)
        target = Target(str(MOUNT))
        if (target.text("/etc/hostname").strip() or "localhost") != s.hostname:
            raise Problem("this is not the system that you chose. Nothing was changed")
        rows = [r for r in fstab(target.text("/etc/fstab")) if r["place"].rstrip("/") in NEEDED and r["fs"] not in ("swap", "tmpfs", "nfs", "nfs4", "cifs", "none")]
        for row in sorted(rows, key=lambda r: r["place"].count("/")):
            device = find_source(row["source"])
            if not device:
                if "nofail" in row["options"] or "noauto" in row["options"]:
                    continue
                raise Problem(f"{row['place']} of this system is on {row['source']}, and that is not here (or still locked, or fstab uses a name that "
                              "can change). Nothing was changed. Use a UUID in fstab, or run t3ossimilator on the running system")
            # Only options that change what is mounted. The others are for the running system.
            keep = [o for o in row["options"] if o.startswith(("subvol=", "subvolid=", "umask=", "fmask=", "dmask=", "uid=", "gid="))] + (["bind"] if "bind" in row["options"] else [])
            place = target.path(row["place"])
            if not place.is_dir():
                raise Problem(f"{row['place']} is in fstab and not a folder. Nothing was changed")
            mount(device, place, ",".join(["rw", *keep]), "" if "bind" in keep else row["fs"] if row["fs"] != "auto" else "")
        self.bind(target)
        return target

    def bind(self, target: Target) -> None:
        for name, fs in (("proc", "proc"), ("sys", "sysfs")):
            mount(name, MOUNT / name, "nosuid,nodev,noexec" + (",ro" if fs == "sysfs" else ""), fs)
        # No efivarfs: nothing in here can change the start entries of the PC.
        sh("mount", "--bind", "/dev", str(MOUNT / "dev"), check=True)
        sh("mount", "--bind", "/dev/pts", str(MOUNT / "dev/pts"), check=True)
        mount("tmpfs", MOUNT / "run", "mode=755,nosuid,nodev", "tmpfs")  # without /run/systemd/system: packages see that systemd does not run here
        mount("tmpfs", MOUNT / "tmp", "mode=1777,nosuid,nodev", "tmpfs")
        names = Path("/etc/resolv.conf").read_text() if Path("/etc/resolv.conf").exists() else ""
        link = MOUNT / "etc/resolv.conf"
        if link.is_symlink():
            place = target.path(os.path.normpath(os.path.join("/etc", os.readlink(link))))
            if str(place).startswith(str(MOUNT / "run")):
                place.parent.mkdir(parents=True, exist_ok=True)
                place.write_text(names)
        elif link.exists():
            OWN.mkdir(parents=True, exist_ok=True)
            (OWN / "resolv.conf").write_text(names)
            sh("mount", "--bind", str(OWN / "resolv.conf"), str(link), check=True)
        if target.exists("/usr/sbin/invoke-rc.d") and not target.exists("/usr/sbin/policy-rc.d"):
            target.write("/usr/sbin/policy-rc.d", f"#!/bin/sh\n{MARK}\nexit 101\n".encode(), 0o755)

    def close(self) -> None:
        if sh("mountpoint", "-q", str(MOUNT)).returncode:
            return
        policy = MOUNT / "usr/sbin/policy-rc.d"
        if policy.is_file() and MARK in policy.read_text(errors="replace"):
            policy.unlink()
        # A daemon that a package script started in here would hold the disk.
        for process in Path("/proc").glob("[0-9]*/root"):
            try:
                if os.readlink(process).startswith(str(MOUNT)):
                    os.kill(int(process.parent.name), 15)
            except OSError:
                continue
        sh("sync")
        unmount(MOUNT)

    def __exit__(self, *_) -> None:
        self.close()


# -------------------------------------------------------------------- wizard
def online() -> bool:
    return sh("curl", "-sSfI", "--max-time", "8", "-o", "/dev/null", "https://deb.debian.org/").returncode == 0


def network() -> None:
    while not online():
        ui.title("This PC is not online yet")
        print("  A network cable works by itself. Packages come from the servers of the installed system.")
        answer = ui.ask("Press Enter to check again, `wifi` for Wi-Fi, or `skip`")
        if answer == "wifi":
            subprocess.run(["nmtui", "connect"])
        elif answer == "skip":
            return


def show(systems: list[System]) -> None:
    for number, s in enumerate(systems, 1):
        print(f"\n  {ui.paint(str(number), 'bold')}  {ui.paint(s.name, 'bold')}, host name {ui.paint(s.hostname, 'bold')}")
        print(f"     users: {', '.join(s.users) or 'none'}. Last used: {s.last_used}")
        print(f"     {s.device} ({s.fs}{', ' + s.subvolume if s.subvolume else ''}, {s.size}) on {s.disk}")
        if s.blocked:
            print(ui.paint(ui.wrap(f"It cannot be refitted: {s.blocked}.", "     "), "yellow"))


def choose(systems: list[System]) -> "System | None":
    """The owner names one system, by number and by host name."""
    while True:
        answer = ui.ask("\nNumber of the system to refit, or `q`")
        if answer == "q":
            return None
        if not answer.isdigit() or not 1 <= int(answer) <= len(systems):
            continue
        s = systems[int(answer) - 1]
        if s.blocked:
            print(f"It cannot be refitted: {s.blocked}.")
            continue
        print(f"\n  You chose {s.name} on {s.disk}.\n  Its files and programs stay. You see each change before it is made.")
        if ui.ask(f"Type its host name ({s.hostname}) to go on, or anything else to go back") == s.hostname:
            return s


def wizard(args) -> int:
    from t3ossimilator import cli
    if os.geteuid() != 0:
        raise Problem("this needs root")
    if not Path("/run/live/medium").exists() and not args.not_live:
        raise Problem("this is for the live USB. On a running system, use `sudo t3ossimilator`")
    asks = not (args.list or args.system)
    if asks and not sys.stdin.isatty():
        raise Problem("the wizard needs a terminal. Without one: live --list --json, then live --system ID --confirm HOSTNAME --config FILE --yes")
    if asks:
        ui.title("t3ossimilator live USB")
        print(ui.wrap("This brings the benefits of t3os to a Linux that is already on this PC. It never formats or partitions a disk. Now it only looks.", "  "))
        network()
    activate()
    if unlock(block_devices(), args.unlock_with or "") if asks or args.unlock_with else False:
        activate()
    systems = scan()
    if args.list:
        print(json.dumps([{"id": s.id, **asdict(s)} for s in systems], indent=1)) if args.json else show(systems)
        return cli.DONE
    if args.system:
        chosen = next((s for s in systems if s.id == args.system), None)
        if not chosen:
            raise Problem(f"there is no system {args.system} on this PC. `live --list --json` shows them")
        if chosen.blocked:
            raise Problem(f"{chosen.name} cannot be refitted: {chosen.blocked}")
        if args.confirm != chosen.hostname:
            raise Problem(f"--confirm must be the host name of the system, {chosen.hostname}")
    else:
        if not systems:
            print("\nThere is no installed Linux on the disks of this PC that this program can read.")
            return cli.ERROR
        show(systems)
        chosen = choose(systems)
        if not chosen:
            return cli.DONE
    with Mounted(chosen) as target:
        if args.verbose:
            target.log = lambda text: print(text, file=sys.stderr, flush=True)
        if args.system:
            code = cli.main(["--root", str(MOUNT), *(["--verbose"] if args.verbose else []), args.do, *(["--yes"] if args.yes else []), *args.rest])
        else:
            code = menu(target, args)
    print("\nThe system is unmounted. Remove the USB stick and start the PC.")
    return code


def menu(target: Target, args) -> int:
    from t3ossimilator import cli
    code = cli.DONE
    while True:
        ui.title("What do you want to do?")
        print("  1  refit this system\n  2  only show what the standard preset would change\n  3  undo an earlier refit\n  4  open a shell in the system\n  5  unmount it and stop")
        answer = ui.ask("Number", "1")
        try:
            if answer == "1":
                args.guard = 0
                code = cli.cmd_guided(target, args)
                print("\nAt its next start, the PC finishes by itself what needs the running system. `t3ossimilator verify` checks the result there.")
            elif answer == "2":
                config = Config(user=target.users()[0].name)
                engine = guided.Engine(target, config)
                cli.show(engine, engine.plan(), diff=True)
            elif answer == "3":
                code = cli.main(["--root", str(MOUNT), "rollback"])
            elif answer == "4":
                subprocess.run(["chroot", str(MOUNT), "/bin/bash", "-l"])
            elif answer == "5":
                return code
        except Problem as problem:
            print(f"\n{problem}", file=sys.stderr)
            code = cli.ERROR
