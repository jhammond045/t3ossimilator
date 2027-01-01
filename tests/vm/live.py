#!/usr/bin/env python3
"""Boots the live USB in a virtual machine and refits a system on its disk. In the bench container: see run-live.sh.

  live.py bios       BIOS. A person at the serial console uses the wizard. Debian is refitted, a second system beside it must not change
  live.py uefi       UEFI with Secure Boot. Scripted: list, wrong host name, plan, apply on Ubuntu
  live.py encrypted  LUKS, Btrfs subvolumes, Arch Linux: unlock, find, refit, look again
"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from lifecycle import IMAGES, SNAPSHOT, Failed  # noqa: E402
from vm import VM, images  # noqa: E402

RESULTS = Path(os.environ.get("RESULTS", "/results"))
ISO = next(iter(sorted(Path("/dist").glob("*-amd64.iso"))), None)
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[()][A-Z0-9]|\r|\x1b[=>78]")


class Console:
    """A person at the serial console."""

    def __init__(self, path: Path) -> None:
        self.socket = socket.socket(socket.AF_UNIX)
        for _ in range(100):
            try:
                self.socket.connect(str(path))
                break
            except OSError:
                time.sleep(0.1)
        self.socket.settimeout(1)
        self.all, self.part, self.at = "", "", 0

    def read(self) -> bool:
        try:
            data = self.socket.recv(65536)
        except socket.timeout:
            return True
        # A serial line brings a few bytes at a time, so a color code can arrive in parts.
        text = self.part + data.decode(errors="replace")
        cut = re.search(r"\x1b(?:\[[0-9;?]*|[()])?$", text)
        text, self.part = (text[:cut.start()], text[cut.start():]) if cut else (text, "")
        self.all += ANSI.sub("", text)
        return bool(data)

    def expect(self, *patterns: str, timeout: int = 120) -> int:
        """Waits for one of the texts after the last one, and returns which."""
        end = time.time() + timeout
        while time.time() < end:
            hits = [(m.end(), i) for i, p in enumerate(patterns) if (m := re.search(p, self.all[self.at:]))]
            if hits:
                stop, which = min(hits)
                self.at += stop
                return which
            if not self.read():
                break
        raise Failed(f"the console never said {patterns}. It ended with:\n{self.all[-1500:]}")

    def type(self, text: str) -> None:
        self.socket.sendall(text.encode() + b"\n")

    def shell(self, command: str, timeout: int = 120) -> "tuple[int, str]":
        """Runs a command in the root shell of the live system."""
        mark = hashlib.sha256(f"{time.time()}".encode()).hexdigest()[:12]
        start = self.at
        self.type(f"{command}; echo E''ND-{mark}-$?")
        self.expect(rf"END-{mark}-(\d+)", timeout=timeout)
        text = self.all[start:self.at]
        code = int(re.search(rf"END-{mark}-(\d+)", text)[1])
        return code, text[:text.rindex(f"END-{mark}")].partition("\n")[2]


class LiveTest:
    def __init__(self, name: str) -> None:
        self.name, self.work, self.out = name, Path("/work") / f"live-{name}", RESULTS / f"live-{name}"
        self.out.mkdir(parents=True, exist_ok=True)
        self.work.mkdir(parents=True, exist_ok=True)
        self.results: list[dict] = []
        self.process = None
        self.console: "Console | None" = None
        self.program = ""  # the hash of the one on the stick

    def check(self, name: str, good: bool, detail: str = "", must: bool = False) -> None:
        self.results.append({"name": name, "ok": bool(good), "detail": "" if good else detail[-3000:]})
        print(f"{'ok  ' if good else 'FAIL'} [live {self.name}] {name}" + ("" if good else f"\n{detail[-3000:]}"), flush=True)
        if must and not good:
            raise Failed(name)

    def system(self, distro: str, port: int, name: str = "") -> VM:
        """An installed system with a user and data, turned off."""
        vm = VM(name or f"{distro}-pc", images() / IMAGES[distro], self.work / (name or distro), port, memory=1500)
        vm.start()
        vm.ssh("cloud-init status --wait", timeout=300)
        if distro == "arch":  # an old package list asks for packages that the servers no longer have
            vm.ssh("pacman-key --init; pacman-key --populate; pacman -Syu --noconfirm --noprogressbar; pacman -Scc --noconfirm", timeout=900)
        vm.ssh("install -o dev -g dev -d /home/dev/work; head -c 3000000 /dev/urandom >/home/dev/work/data.bin; chown dev: /home/dev/work/data.bin; echo 'alias mine=1' >>/home/dev/.bashrc; sync")
        vm.before = self.files(vm)
        vm.stop()
        return vm

    @staticmethod
    def files(vm: VM) -> dict:
        text = vm.ssh(SNAPSHOT.replace("etc usr/local home", "etc usr/local home boot")).stdout
        return {line.split(" ", 2)[2] if line[0] == "L" else line.split(" ", 3)[3]: line for line in text.splitlines()}

    def boot(self, disks: list, firmware: str = "bios") -> Console:
        serial = self.work / "serial.sock"
        serial.unlink(missing_ok=True)
        command = ["qemu-system-x86_64", "-machine", "q35,accel=kvm,smm=on", "-cpu", "host", "-smp", "3", "-m", "2048",
                   "-drive", f"if=none,id=stick,format=raw,readonly=on,file={ISO}", "-device", "qemu-xhci", "-device", "usb-storage,drive=stick,bootindex=1,removable=on",
                   *[x for i, d in enumerate(disks) for x in ("-drive", f"if=none,id=d{i},file={d},cache=unsafe", "-device", f"virtio-blk-pci,drive=d{i},serial=disk{i}")],
                   "-nic", "user,model=virtio-net-pci", "-device", "virtio-rng-pci", "-display", "none", "-vga", "std",
                   "-serial", f"unix:{serial},server,nowait", "-monitor", f"unix:{self.work}/monitor,server,nowait"]
        if firmware == "uefi":
            shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.ms.fd", self.work / "vars.fd")
            command += ["-global", "driver=cfi.pflash01,property=secure,value=on", "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.ms.fd",
                        "-drive", f"if=pflash,format=raw,unit=1,file={self.work}/vars.fd"]
        self.process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
        self.console = Console(serial)
        return self.console

    def picture(self, name: str) -> None:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(self.work / "monitor"))
            s.sendall(f"screendump {self.work}/shot.ppm\n".encode())
            time.sleep(1.5)
        subprocess.run(["convert", str(self.work / "shot.ppm"), str(self.out / f"{name}.png")], check=False)

    def power_off(self) -> None:
        self.program = re.search(r"[0-9a-f]{64}", self.console.shell("sha256sum /usr/local/bin/t3ossimilator")[1])[0]
        self.console.type("poweroff")
        try:
            self.process.wait(90)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def hash(self, disk: Path) -> str:
        """Of what the disk holds, not of how the image file stores it."""
        done = subprocess.run(f"qemu-img convert -O raw '{disk}' '{self.work}/raw' && sha256sum <'{self.work}/raw' && rm '{self.work}/raw'", shell=True, capture_output=True, text=True, check=True)
        return done.stdout.split()[0]

    def after(self, vm: VM) -> None:
        """The refitted system starts from its own disk and finishes by itself."""
        vm.start()
        end = time.time() + 1500
        while time.time() < end and vm.ssh("systemctl is-enabled t3ossimilator-resume.service").stdout.strip() == "enabled":
            time.sleep(5)
        log = vm.ssh("journalctl -u t3ossimilator-resume.service --no-pager -o cat").stdout
        (self.out / "resume.log").write_text(log)
        self.check("the first start finishes the work, and the service turns itself off", vm.ssh("systemctl is-enabled t3ossimilator-resume.service").stdout.strip() != "enabled", log)
        verify = vm.ssh("t3ossimilator verify")
        (self.out / "verify.log").write_text(verify.stdout + verify.stderr)
        self.check("verify", verify.returncode == 0, verify.stdout)
        now = self.files(vm)
        same = [p for p in vm.before if p.startswith("home/dev/work") or p in ("etc/fstab", "etc/hostname", "etc/passwd", "etc/ssh/sshd_config")]
        changed = [p for p in same if now.get(p) != vm.before[p]]
        self.check("the user's files and the base settings are the same", same and not changed, str(changed))
        self.check("the user's shell file keeps its lines", "alias mine=1" in vm.ssh("cat /home/dev/.bashrc").stdout)
        self.check("nothing of the live USB is left", not vm.ssh("ls /usr/sbin/policy-rc.d 2>/dev/null").stdout.strip())
        failed = vm.ssh("systemctl --failed --no-legend --plain").stdout
        self.check("no service failed", not failed.strip(), failed)
        undo = vm.ssh("t3ossimilator rollback --all --yes")
        self.check("rollback works too", undo.returncode == 0, undo.stdout[-1500:] + undo.stderr)
        now = self.files(vm)
        wrong = [p for p in vm.before if p.startswith(("home/dev", "etc/ssh", "etc/fstab", "etc/default/grub", "boot")) and now.get(p) != vm.before[p]]
        self.check("and gives the old files back", not wrong, str(wrong))

    # ------------------------------------------------------------------
    def bios(self) -> None:
        pc, other = self.system("debian", 2301), self.system("ubuntu", 2302, "ubuntu-other")
        other_hash = self.hash(other.disk)
        console = self.boot([pc.disk, other.disk])
        console.expect("t3ossimilator live USB", timeout=180)
        self.check("the stick starts with BIOS, and the wizard opens by itself", True)
        console.expect("Number of the system to refit", timeout=90)
        found = console.all
        self.check("it finds both systems", "debian-pc" in found and "ubuntu-other" in found and "disk0" not in found, found[-1500:])
        self.picture("wizard")
        number = re.search(r"(\d)\s+Debian GNU/Linux 13", found)[1]
        console.type(number)
        console.expect("Type its host name")
        console.type("yes")  # not the name: back to the question
        self.check("a wrong host name goes back", console.expect("Number of the system to refit") == 0)
        console.type(number)
        console.expect("Type its host name")
        console.type("debian-pc")
        console.expect("What do you want to do")
        console.expect(r"Number \[1\]")
        console.type("1")
        questions = [(r"Which account do agents use\?.*: $", ""), (r"Number \[2\]: $", ""), (r"Enter goes on: $", ""), (r"Accept this\? \(y/N\): $", "y"),
                     (r"Nothing goes without your yes \(y/N\): $", "n"), (r"Show each changed file\? \(y/N\): $", "n"), (r"Make these changes\? \(y/N\): $", "y")]
        asked = []
        while True:
            which = console.expect(*[q for q, _ in questions], r"Number \[1\]: $", timeout=1500)
            if which == len(questions):
                break
            asked.append(which)
            console.type(questions[which][1])
        self.check("the guided mode asks about the account, modules, risks and the changes", {0, 1, 2, 3, 5, 6} <= set(asked), str(asked))
        self.check("the refit is done", "Done." in console.all and "FAILED" not in console.all, console.all[-3000:])
        console.type("5")
        console.expect("The system is unmounted", timeout=90)
        code, mounts = console.shell("findmnt -rno TARGET | grep t3ossimilator; lsblk -o NAME,MOUNTPOINTS")
        self.check("nothing stays mounted", "/run/t3ossimilator" not in mounts, mounts)
        self.power_off()
        self.check("the other system did not change by one byte", self.hash(other.disk) == other_hash)
        self.after(pc)
        pc.stop()

    # ------------------------------------------------------------------
    def uefi(self) -> None:
        pc = self.system("ubuntu", 2303)
        before = self.hash(pc.disk)
        console = self.boot([pc.disk], "uefi")
        self.picture("firmware")
        console.expect("Number of the system to refit", timeout=240)
        self.check("the stick starts with UEFI", True)
        self.picture("wizard")
        console.type("q")
        console.expect("This is a shell")
        _, state = console.shell("od -An -tu1 /sys/firmware/efi/efivars/SecureBoot-*")
        self.check("with Secure Boot on", state.split()[-1:] == ["1"], state)
        code, text = console.shell("t3ossimilator live --list --json >/tmp/list; python3 -c 'import json; print(json.load(open(\"/tmp/list\"))[0][\"id\"])'")
        system = text.split()[-1]
        code, text = console.shell(f"t3ossimilator live --system {system} --confirm other --do apply --yes")
        self.check("a wrong host name stops a script too", code == 1 and "must be the host name" in text, text)
        code, text = console.shell("grep -c . /proc/mounts; ss -Htln; ls /usr/sbin/sshd")
        self.check("the live system listens on no port", "LISTEN" not in text, text)
        console.shell("sync")
        code, _ = console.shell("sha256sum /dev/vda >/tmp/disk", timeout=300)
        code, text = console.shell("cat /tmp/disk")
        self.check("looking changed no byte of the disk", before in text, text)
        code, text = console.shell(f"t3ossimilator live --system {system} --confirm ubuntu-pc --do plan -- --preset standard | tail -n 30", timeout=300)
        self.check("plan", "changes." in text, text)
        approve = "--approve always-on --approve vendor-repos --approve remote-installers"
        code, text = console.shell(f"t3ossimilator live --system {system} --confirm ubuntu-pc --do apply --yes -- --preset standard {approve} >/tmp/apply.log 2>&1", timeout=1500)
        _, log = console.shell("tail -n 40 /tmp/apply.log")
        self.check("apply", code == 0, log, must=True)
        self.power_off()
        self.after(pc)
        pc.stop()

    # ------------------------------------------------------------------
    def encrypted(self) -> None:
        pc = self.system("arch", 2304)
        target = self.work / "encrypted.qcow2"
        # Partitions are made here: the stick has no tool for that.
        raw = self.work / "encrypted.raw"
        subprocess.run(f"truncate -s 20G '{raw}' && printf 'label: gpt\\n,512M,U\\n,,L\\n' | sfdisk -q '{raw}' && qemu-img convert -O qcow2 '{raw}' '{target}' && rm '{raw}'", shell=True, check=True)
        console = self.boot([pc.disk, target])
        console.expect("Number of the system to refit", timeout=240)
        console.type("q")
        console.expect("This is a shell")
        # The live system's own shell copies the system to an encrypted disk, laid out as Omarchy and archinstall do it.
        code, text = console.shell(r"""set -e; printf secret >/tmp/pass; mkfs.vfat -n BOOT /dev/vdb1 >/dev/null; """
                                   r"""cryptsetup luksFormat -q --pbkdf-memory 65536 --key-file /tmp/pass /dev/vdb2; cryptsetup open --key-file /tmp/pass /dev/vdb2 making; """
                                   r"""mkfs.btrfs -q /dev/mapper/making; mkdir -p /mnt/new /mnt/old; mount /dev/mapper/making /mnt/new; for s in @ @home @log @pkg; do btrfs -q subvolume create /mnt/new/$s; done; set +e; echo made""", timeout=180)
        self.check("an encrypted disk with subvolumes is made", "made" in text, text, must=True)
        code, text = console.shell(r"""old=$(lsblk -nrpo PATH,FSTYPE /dev/vda | awk '$2=="btrfs"{print $1}'); mount -o ro $old /mnt/old; cp -ax /mnt/old/. /mnt/new/@/; """
                                   r"""cp -a /mnt/new/@/home/. /mnt/new/@home/; rm -rf /mnt/new/@/home/dev; mkdir -p /mnt/new/@/boot/efi; u=$(blkid -s UUID -o value /dev/mapper/making); b=$(blkid -s UUID -o value /dev/vdb1); """
                                   r"""printf "UUID=$u / btrfs rw,subvol=/@ 0 0\nUUID=$u /home btrfs rw,subvol=/@home 0 0\nUUID=$u /var/log btrfs rw,subvol=/@log 0 0\nUUID=$u /var/cache/pacman/pkg btrfs rw,subvol=/@pkg 0 0\nUUID=$b /boot/efi vfat rw,umask=0077 0 2\n" >/mnt/new/@/etc/fstab; """
                                   r"""echo locked-pc >/mnt/new/@/etc/hostname; btrfs -q subvolume snapshot /mnt/new/@ /mnt/new/@/.snapshots-1 || true; mkdir -p /mnt/new/@/.snapshots/1; btrfs -q subvolume snapshot -r /mnt/new/@ /mnt/new/@/.snapshots/1/snapshot; """
                                   r"""sha256sum /mnt/new/@home/dev/work/data.bin | cut -c1-20; umount /mnt/old /mnt/new; cryptsetup close making""", timeout=400)
        data = re.findall(r"^[0-9a-f]{20}$", text, re.M)
        self.check("the system is copied", code == 0 and data, text, must=True)
        # The wizard as a person uses it
        console.type("t3ossimilator live")
        console.expect(r"/dev/vdb2 .* is encrypted", timeout=60)
        console.expect(r"Unlock it")
        console.type("y")
        console.expect("passphrase", timeout=30)
        console.type("wrong")
        console.expect("Unlock it", timeout=60)
        console.type("y")
        console.expect("passphrase", timeout=30)
        console.type("secret")
        console.expect("Number of the system to refit", timeout=90)
        found = console.all[console.all.rindex("is encrypted"):]
        self.check("it finds the encrypted system once, and no snapshot", found.count("locked-pc") == 1, found[-1500:])
        self.check("it says where", "@" in found and "LUKS" not in found, found[-800:])
        number = re.findall(r"(\d)\s+Arch Linux, host name (\S+)", found)
        console.type(next(n for n, host in number if host.startswith("locked")))
        console.expect("Type its host name")
        console.type("locked-pc")
        console.expect(r"Number \[1\]: $", timeout=60)
        console.type("4")
        console.expect(r"[#$] $", timeout=30)
        code, text = console.shell("findmnt -rno TARGET,SOURCE | grep -v ^/proc; cat /etc/hostname")
        self.check("its home, log and EFI folders are mounted from the right places", all(re.search(rf"{p} \S*{s}", text) for p, s in
                   (("/home", "@home"), ("/var/log", "@log"), ("/boot/efi", "vdb1"))), text)
        console.type("exit")
        console.expect(r"Number \[1\]: $", timeout=60)
        console.type("5")
        console.expect("The system is unmounted", timeout=60)
        system = json.loads("".join(re.findall(r"^\[.*^\]", console.shell("t3ossimilator live --list --json 2>/dev/null")[1], re.M | re.S)) or "[]")
        chosen = next(s["id"] for s in system if s["hostname"] == "locked-pc")
        code, text = console.shell(f"t3ossimilator live --system '{chosen}' --confirm locked-pc --do apply --yes -- --preset minimal --enable swap --enable firewall --approve security-firewall >/tmp/a.log 2>&1", timeout=900)
        _, log = console.shell("tail -n 45 /tmp/a.log")
        self.check("apply", code == 0, log)
        code, text = console.shell(f"t3ossimilator live --system '{chosen}' --confirm locked-pc --do plan -- | tail -n 5", timeout=200)
        self.check("a second look finds nothing to change", "Nothing to change" in text, text)
        code, text = console.shell(f"t3ossimilator live --system '{chosen}' --confirm locked-pc --do rollback --yes -- --all | tail -n 40", timeout=400)
        self.check("the stick can undo it", code == 0 and "Undone." in text, text)
        code, text = console.shell("mount -o ro,subvol=@home /dev/mapper/luks-* /mnt/new; sha256sum /mnt/new/dev/work/data.bin | cut -c1-20; umount /mnt/new")
        self.check("the data is the same", data[0] in text, text)
        self.power_off()

    def main(self) -> int:
        try:
            self.check("there is an image", ISO is not None, must=True)
            getattr(self, self.name)()
        except Failed as problem:
            self.check("the test went to its end", False, str(problem))
        except Exception as error:  # noqa: BLE001 - the report needs every reason
            self.check("the test itself", False, repr(error))
        finally:
            if self.console:
                (self.out / "console.log").write_text(self.console.all)
            if self.process and self.process.poll() is None:
                self.process.kill()
        bad = [r for r in self.results if not r["ok"]]
        (self.out / "results.json").write_text(json.dumps({"distro": "live", "scenario": self.name, "program": self.program, "checks": self.results}, indent=1))
        owner = os.stat(RESULTS)  # the container is root, and the person who runs the tests is not
        for path in (self.out, *self.out.iterdir()):
            os.chown(path, owner.st_uid, owner.st_gid)
        print(f"== live {self.name}: {len(self.results) - len(bad)} of {len(self.results)} checks passed", flush=True)
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(LiveTest(sys.argv[1]).main())
