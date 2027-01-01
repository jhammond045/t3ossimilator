#!/usr/bin/env python3
"""Makes /images/omarchy.qcow2: Arch Linux with the repository, packages and security setup of Omarchy.

Omarchy has no cloud image, and its installer needs a person. So this is not a full Omarchy install: it has no graphical
session, no disk encryption and the boot loader of the Arch image. docs/TESTED.md says so.
"""
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vm import VM, images  # noqa: E402

KEYS = ("40DFB630FF42BCFFB047046CF0134EE680CAC571", "0C370F6E842C95CE724A651F8421F6BC798B6132")
SCRIPT = r"""
set -euxo pipefail
pacman-key --init; pacman-key --populate archlinux
cat >>/etc/pacman.conf <<'E'
[omarchy]
Server = https://pkgs.omarchy.org/stable/$arch
E
# The keyring package brings the keys, and this compares them with the known fingerprints before it trusts them.
pacman -Syu --noconfirm --noprogressbar >/dev/null
curl -fsSL -o /root/keyring.pkg "https://pkgs.omarchy.org/stable/x86_64/$(pacman -Sp --print-format %f omarchy-keyring)"
mkdir /root/k; tar -xf /root/keyring.pkg -C /root/k
found=$(gpg --show-keys --with-colons /root/k/usr/share/pacman/keyrings/omarchy.gpg | awk -F: '$1=="fpr"{print $10}')
for f in @KEYS@; do grep -qx "$f" <<<"$found"; done
pacman -U --noconfirm /root/keyring.pkg; pacman-key --populate omarchy
pacman -S --noconfirm --noprogressbar --needed omarchy-settings >/dev/null
pacman -S --noconfirm --noprogressbar --needed omarchy ufw snapper zram-generator docker google-chrome >/dev/null
install -m 644 /usr/share/omarchy/etc-overrides/os-release /etc/os-release
@RESTART@
set -euxo pipefail
ufw default deny incoming; ufw default allow outgoing; ufw allow 22/tcp; ufw --force enable; systemctl enable ufw
printf '[zram0]\nzram-size = ram / 2\n' >/etc/systemd/zram-generator.conf
snapper --no-dbus -c root create-config / || true
systemctl disable greetd.service || true
yes | pacman -Scc >/dev/null || true
rm -rf /root/k /root/keyring.pkg
# The next start is a new PC again
cloud-init clean --logs --machine-id; rm -f /etc/ssh/ssh_host_*; userdel -r dev || true; rm -f /root/.ssh/authorized_keys
fstrim -av; sync
systemd-run --on-active=3 systemctl poweroff  # from inside: the key for SSH is gone
"""


def main() -> None:
    out = images() / "omarchy.qcow2"
    if out.exists():
        return
    vm = VM("omarchy-make", images() / "arch.qcow2", Path("/work/omarchy-make"), 2290, memory=int(os.environ.get("MEMORY", "2048")))
    vm.start()
    vm.ssh("cloud-init status --wait", timeout=300)
    for part in SCRIPT.replace("@KEYS@", " ".join(KEYS)).split("@RESTART@"):
        r = vm.ssh("bash -s", input=part, timeout=900)
        print(r.stdout[-1500:], r.stderr[-3000:], f"exit {r.returncode}", flush=True)
        if r.returncode:
            sys.exit(1)
        if "userdel" not in part:
            vm.reboot()  # ufw needs the modules of the new kernel
    vm.process.wait(400)
    part = out.with_suffix(".part")
    subprocess.run(["qemu-img", "convert", "-c", "-O", "qcow2", str(vm.disk), str(part)], check=True)
    os.chown(part, out.parent.stat().st_uid, out.parent.stat().st_gid)
    part.rename(out)


if __name__ == "__main__":
    main()
