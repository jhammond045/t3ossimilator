#!/usr/bin/env python3
"""Runs the whole life of a refit in a virtual machine. In the bench container: see run.sh.

  lifecycle.py <debian|ubuntu|arch|omarchy> <scenario> [port]

Scenarios do not depend on each other, so they can run at the same time:
  standard   plan changes nothing; apply; verify; repeat; restart; drift; rollback gives the old system back
  full       every module and risk; the guard undoes unconfirmed changes, and a new connection confirms
  slim       previews; refusals; approved removal; rollback
  guided     the one-line installer and the questions, typed at a terminal; confirm; rollback
  wifi       Wi-Fi power saving, with simulated cards
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vm import VM, images  # noqa: E402

IMAGES = {"debian": "debian-13.qcow2", "ubuntu": "ubuntu-22.04.img", "arch": "arch.qcow2", "omarchy": "omarchy.qcow2"}
T = "/root/t3ossimilator"
SNAPSHOT = r"""
export LC_ALL=C
cd /; { find etc usr/local home root/.ssh -xdev \( -type f -o -type l \) 2>/dev/null | grep -vE '^(etc/ld.so.cache|etc/.updated|etc/.pwd.lock|home/dev/\.cache|home/dev/\.bash_history)' |
 sort | while read -r f; do if [ -L "$f" ]; then echo "L $(readlink "$f") $f"; else echo "F $(sha256sum <"$f" | cut -c1-16) $(stat -c %a:%U:%G "$f") $f"; fi; done; }
"""
PACKAGES = {"apt": "dpkg-query -W -f '${db:Status-Status} ${Package}\\n' | sed -n 's/^installed //p' | sort", "pacman": "pacman -Qq | sort"}


PROGRAM = hashlib.sha256(Path("/dist/t3ossimilator").read_bytes()).hexdigest()


class Failed(Exception):
    pass


class Test:
    def __init__(self, distro: str, scenario: str, port: int) -> None:
        self.distro, self.scenario = distro, scenario
        self.out = Path(os.environ.get("RESULTS", "/results")) / f"{distro}-{scenario}"
        self.out.mkdir(parents=True, exist_ok=True)
        self.results: list[dict] = []
        self.family = "apt" if distro in ("debian", "ubuntu") else "pacman"
        self.vm = VM(f"{distro}-{scenario}", images() / IMAGES[distro], Path("/work") / f"{distro}-{scenario}", port,
                     memory=int(os.environ.get("MEMORY", "2048")))

    def check(self, name: str, good: bool, detail: str = "") -> None:
        self.results.append({"name": name, "ok": bool(good), "detail": "" if good else detail[-3000:]})
        print(f"{'ok  ' if good else 'FAIL'} [{self.distro} {self.scenario}] {name}" + ("" if good else f"\n{detail[-3000:]}"), flush=True)

    def run(self, name: str, command: str, codes=(0,), timeout: int = 1500, user: str = "root", must: bool = False):
        began = time.time()
        r = self.vm.ssh(command, timeout=timeout, user=user)
        (self.out / f"{len(self.results):02}-{re.sub(r'[^a-z0-9]+', '-', name.lower())[:50]}.log").write_text(
            f"$ {command}\n{r.stdout}\n--- stderr\n{r.stderr}\n--- exit {r.returncode}, {time.time() - began:.0f} s\n")
        good = r.returncode in codes
        self.check(f"{name} ({time.time() - began:.0f} s)", good, f"exit {r.returncode}, wanted {codes}\n{r.stdout[-2200:]}\n{r.stderr[-800:]}")
        if must and not good:
            raise Failed(name)
        return r

    def snapshot(self) -> "tuple[dict, set]":
        files = {line.split(" ", 2)[2] if line[0] == "L" else line.split(" ", 3)[3]: line for line in self.vm.ssh(SNAPSHOT).stdout.splitlines()}
        return files, set(self.vm.ssh(PACKAGES[self.family]).stdout.split())

    def prepare(self) -> None:
        self.vm.start()
        self.vm.ssh("cloud-init status --wait", timeout=300)
        self.vm.copy(Path("/dist/t3ossimilator"), T)
        # The program needs this on every system, and t3ossimilator does not do it by itself.
        update = {"apt": "apt-get -qq update", "pacman": "pacman-key --init >/dev/null 2>&1; pacman-key --populate >/dev/null 2>&1; pacman -Syu --noconfirm --noprogressbar >/dev/null 2>&1; echo"}
        self.run("prepare the system", update[self.family], must=True)
        if self.family == "pacman":
            self.vm.reboot()

    # ------------------------------------------------------------------
    def standard(self) -> None:
        files, packages = self.snapshot()
        plan = self.run("plan says that changes are pending", f"{T} plan --user dev --json", (2,), must=True)
        self.run("plan works without root", "cp /root/t3ossimilator /tmp/t && chmod 755 /tmp/t && runuser -u dev -- /tmp/t plan --user dev", (2,))
        self.check("plan changed nothing", self.snapshot() == (files, packages), "files or packages differ")
        facts = json.loads(plan.stdout)["facts"]
        self.check("plan reads the PC", facts["hostname"] == self.vm.name and facts["root_fs"] in ("ext4", "btrfs", "xfs"), str(facts))
        self.run("apply without approvals asks for them", f"{T} apply --user dev --preset minimal --enable awake --disable base-tools --no-save-config --yes", (3,), must=True)
        approve = "--approve always-on --approve vendor-repos --approve remote-installers"
        self.run("apply the standard preset", f"{T} apply --user dev --preset standard {approve} --yes", (0,), 2700, must=True)
        self.run("verify", "t3ossimilator verify", must=True)
        again = self.run("apply again", "t3ossimilator apply --yes", must=True)
        self.check("the second apply changes nothing", "Nothing to change" in again.stdout, again.stdout)
        self.run("plan agrees", "t3ossimilator plan", (0,))
        self.agents("before the restart")
        self.vm.reboot()
        self.run("verify after the restart", "t3ossimilator verify")
        self.agents("after the restart")
        failed = self.vm.ssh("systemctl --failed --no-legend --plain").stdout
        self.check("no system service failed", not failed.strip(), failed)
        failed = self.as_dev("systemctl --user --failed --no-legend --plain").stdout
        self.check("no user service failed", not failed.strip(), failed)
        self.run("t3os doctor runs", "runuser -l dev -c 'python3 /usr/local/bin/t3os-doctor' || true")
        # a local change stays
        self.vm.ssh("echo '# mine' >>/etc/security/limits.d/90-t3os.conf; echo 'alias mine=true' >>/home/dev/.bashrc; rm /etc/systemd/sleep.conf.d/90-t3os.conf")
        drift = self.run("plan keeps local changes", "t3ossimilator plan", (0,))
        self.check("it says which", drift.stdout.count("keep ") >= 2, drift.stdout)
        undo = self.run("rollback of everything", "t3ossimilator rollback --all --yes", must=True)
        self.check("rollback keeps a file that was changed later", "90-t3os.conf was changed after the run" in undo.stdout, undo.stdout)
        self.vm.ssh("rm -f /etc/security/limits.d/90-t3os.conf; sed -i '/alias mine/d' /home/dev/.bashrc")
        self.compare(files, packages)
        self.vm.reboot()
        self.check("the PC starts after the rollback", self.vm.ssh("true", user="dev").returncode == 0)

    def as_dev(self, script: str):
        return self.vm.ssh(f"export XDG_RUNTIME_DIR=/run/user/$(id -u); {script}", user="dev", timeout=300)

    def agents(self, when: str) -> None:
        """What an agent uses, over plain SSH as the user."""
        # The bash of Arch reads no .bashrc for a plain `ssh HOST command`. docs/PARITY.md says to use a login shell there.
        shell = "bash -lc" if self.family == "pacman" else "eval"
        r = self.as_dev(f"{shell} 'for t in git gh jq rg fd tmux claude codex t3 node bun uv; do command -v $t >/dev/null || echo missing $t; done'")
        self.check(f"SSH finds the tools {when}", r.returncode == 0 and not r.stdout.strip(), r.stdout + r.stderr)
        r = self.as_dev("for i in $(seq 45); do curl -s -o /dev/null --max-time 5 http://127.0.0.1:3773/ && break; sleep 2; done; systemctl --user is-active t3code.service; curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:3773/; echo; ss -Htln 'sport = :3773'")
        self.check(f"T3 Code answers, only on this PC {when}", r.stdout.startswith("active\n") and "0.0.0.0:3773" not in r.stdout and "*:3773" not in r.stdout and "\n000" not in r.stdout, r.stdout + r.stderr)
        r = self.as_dev("python3 - <<'PY'\n" + AGENT + "\nPY")
        (self.out / f"agent-{when.replace(' ', '-')}.log").write_text(r.stdout[-4000:] + r.stderr)
        self.check(f"an agent sees and uses its own screen {when}", "AGENT-OK" in r.stdout, r.stdout[-1500:] + r.stderr[-1500:])
        shot = self.as_dev("base64 -w0 /tmp/agent.png").stdout
        if shot:
            import base64
            (self.out / f"agent-{when.replace(' ', '-')}.png").write_bytes(base64.b64decode(shot))

    def compare(self, files: dict, packages: set) -> None:
        now, have = self.snapshot()
        # Package scripts of the distribution change these, also when the package goes.
        noise = re.compile(r"etc/(passwd|group|shadow|gshadow|subuid|subgid)-?$|etc/(alternatives|ssl/certs|fonts|java|ca-certificates|systemd/(system|user)/.*wants|rc\d\.d|init\.d|default|"
                           r"apparmor\.d|xdg|X11|dbus-1|profile\.d|pulse|ImageMagick|sgml|xml|vulkan|OpenCL|glvnd|ld\.so|lightdm|emacs|python|ghostscript|cups|sane|openal|udev|logrotate|pam|"
                           r"dconf|gtk|cron|apt/sources|sysctl\.d/(README|99)|mailcap|magic|environment|avahi|ufw|pipewire|wireplumber|perl|libva|libpaper|papersize|tigervnc|papirus|skel)")
        changed = [p for p, line in files.items() if now.get(p) != line and not noise.search(p)]
        self.check("rollback gives every old file back", not changed, "\n".join(f"{files[p]}  ->  {now.get(p)}" for p in changed[:40]))
        # What the user's programs made for themselves stays, such as Chrome's profile. docs/RECOVERY.md says so.
        data = re.compile(r"home/dev/\.(codex|claude|t3|config/google-chrome|config/chromium|local/share/vite-plus|cache|bun|npm)/")
        left = [p for p in now if p not in files and re.search(r"t3os|google-(chrome|linux)|tailscale|github-cli", p) and not data.match(p)]
        self.check("rollback leaves no file of t3ossimilator", not left, "\n".join(left))
        gone, extra = packages - have, have - packages
        self.check("rollback gives the old packages back", not gone, " ".join(sorted(gone)))
        self.check("rollback removes the added packages", len(extra) <= 3, f"{len(extra)}: {' '.join(sorted(extra)[:60])}")

    # ------------------------------------------------------------------
    def full(self) -> None:
        r = self.vm.ssh("true", user="dev", options=("-o", "PreferredAuthentications=none", "-v"))
        self.check("passwords work before", "password" in r.stderr, r.stderr[-600:])
        light = "--disable dev-tools --disable agents --disable agent-updates --disable t3code --disable screens --disable electron-build --disable base-tools --disable browser --disable github-cli"
        first = self.run("security choices are not made without approval", f"{T} apply --user dev --preset full --enable swap {light} --yes", (3,), must=True)
        self.check("sudo still asks", self.as_dev("sudo -n true").returncode != 0, first.stdout)
        ssh = self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout
        self.check("sshd still allows passwords", "yes" in ssh, ssh)
        risks = "always-on restarts security-sudo security-userns security-ssh security-firewall network-exposure vendor-repos".split()
        approve = " ".join(f"--approve {r}" for r in risks)
        applied = self.run("apply with every approval and a short guard", f"t3ossimilator apply {approve} --guard 20 --yes", must=True)
        self.check("it asks for a confirmation", "t3ossimilator confirm" in applied.stdout, applied.stdout[-800:])
        self.run("verify", "t3ossimilator verify")
        self.check("sudo needs no password", self.as_dev("sudo -n true").returncode == 0)
        if self.distro == "omarchy":
            self.ufw_stays(applied.stdout)
            return
        rules = self.vm.ssh("nft list table inet t3os").stdout
        self.check("the firewall is on", "reject" in rules and "22" in rules, rules)
        self.check("sshd refuses passwords", "no" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        time.sleep(35)
        self.check("the guard undid the firewall", self.vm.ssh("nft list table inet t3os").returncode != 0)
        self.check("the guard undid sshd", "yes" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        self.check("the guard kept the rest", self.as_dev("sudo -n true").returncode == 0)
        self.run("apply again", "t3ossimilator apply --guard 60 --yes", must=True)
        self.run("confirm from a new connection", "sudo t3ossimilator confirm", user="dev")
        time.sleep(65)
        self.check("the firewall stays after the confirmation", self.vm.ssh("nft list table inet t3os").returncode == 0)
        self.vm.reboot()
        self.run("verify after the restart", "t3ossimilator verify")
        self.check("the firewall is on after the restart", self.vm.ssh("nft list table inet t3os").returncode == 0)
        self.check("a program of the firewall's net is reachable", self.vm.ssh("true").returncode == 0)
        r = self.vm.ssh("mv /home/dev/.ssh/authorized_keys /root/k; t3ossimilator rollback --only ssh-keys-only --yes $(t3ossimilator status --json | python3 -c "
                        "'import json,sys; print([r[\"id\"] for r in json.load(sys.stdin)[\"runs\"] if \"ssh-keys-only\" in r[\"modules\"]][-1])') >/dev/null; "
                        "t3ossimilator apply --yes --guard 0; c=$?; mv /root/k /home/dev/.ssh/authorized_keys; exit $c")
        self.check("without a key, password logins stay", r.returncode == 1 and "nobody could log in" in r.stdout and "yes" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout, r.stdout[-1500:] + r.stderr)
        self.run("rollback of everything", "t3ossimilator rollback --all --yes", must=True)
        self.check("sudo asks again", self.as_dev("sudo -n true").returncode != 0)
        self.check("the firewall is gone", self.vm.ssh("nft list table inet t3os").returncode != 0)
        masked = self.vm.ssh("systemctl is-enabled suspend.target").stdout.strip()
        self.check("the PC can sleep again", masked != "masked", masked)
        self.vm.reboot()
        self.check("the PC starts after the rollback", self.vm.ssh("true", user="dev").returncode == 0)

    def ufw_stays(self, text: str) -> None:
        """Omarchy has ufw. The firewall of t3os stays out, and the guard covers sshd alone."""
        self.check("it says that ufw protects the PC", "ufw already protects this PC" in " ".join(text.split()), text)
        ufw = "ufw status verbose; iptables -S | grep -c ufw"
        before = self.vm.ssh(ufw).stdout
        self.check("ufw is on, and there is no second firewall", "Status: active" in before and self.vm.ssh("nft list table inet t3os").returncode != 0, before)
        self.check("sshd refuses passwords", "no" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        time.sleep(35)
        self.check("the guard undid sshd", "yes" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        self.run("apply again", "t3ossimilator apply --guard 60 --yes", must=True)
        self.run("confirm from a new connection", "sudo t3ossimilator confirm", user="dev")
        self.vm.reboot()
        self.run("verify after the restart", "t3ossimilator verify")
        self.check("sshd still refuses passwords", "no" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        snapshots = self.vm.ssh("snapper -c root list").stdout
        self.check("there is a snapshot from before each run", "before t3ossimilator" in snapshots, snapshots)
        self.run("rollback of everything", "t3ossimilator rollback --all --yes", must=True)
        self.check("sudo asks again", self.as_dev("sudo -n true").returncode != 0)
        self.check("ufw did not change", self.vm.ssh(ufw).stdout == before)
        self.vm.reboot()
        self.check("the PC starts after the rollback", self.vm.ssh("true", user="dev").returncode == 0)

    # ------------------------------------------------------------------
    def wifi(self) -> None:
        """Wi-Fi power saving, with the simulated cards of the kernel. Ubuntu with NetworkManager, the others without."""
        manager = self.distro == "ubuntu"
        prepare = {"ubuntu": "apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y linux-modules-extra-$(uname -r) network-manager hostapd iw >/dev/null 2>&1",
                   "debian": "apt-get update -qq; DEBIAN_FRONTEND=noninteractive apt-get install -y iw >/dev/null 2>&1"}.get(self.distro, "pacman -S --noconfirm --needed iw >/dev/null 2>&1")
        if not manager:  # many real cards start with power saving on, and the simulated ones do not
            prepare += '; echo \'ACTION=="add", SUBSYSTEM=="net", ENV{DEVTYPE}=="wlan", RUN+="\'$(command -v iw)\' dev $name set power_save on"\' >/etc/udev/rules.d/10-test-card.rules; udevadm control --reload'
        self.run("prepare simulated Wi-Fi cards", f"{prepare}; echo mac80211_hwsim >/etc/modules-load.d/hwsim.conf; modprobe mac80211_hwsim radios=2 && sleep 2 && ls -d /sys/class/net/*/phy80211", must=True)
        card = "card=$(ls -d /sys/class/net/*/phy80211 | head -1 | cut -d/ -f5); other=$(ls -d /sys/class/net/*/phy80211 | tail -1 | cut -d/ -f5); "
        ready = card + "sleep 3; "
        if manager:  # it sets this when it connects, so there has to be a network
            ready += ("nmcli device set $other managed no; printf 'interface=%s\\nssid=refit\\nchannel=1\\nhw_mode=g\\n' $other >/tmp/ap.conf; pkill hostapd; hostapd -B /tmp/ap.conf >/dev/null; "
                      "nmcli -t connection show refit >/dev/null 2>&1 || nmcli connection add type wifi ifname $card con-name refit ssid refit ipv4.method link-local ipv6.method disabled >/dev/null; "
                      "for i in $(seq 5); do nmcli -w 20 connection up refit && break; sleep 2; done; nmcli -t -f DEVICE,STATE device; journalctl -u NetworkManager -n 12 --no-pager -o cat >&2; ")
        look = ready + "iw dev $card get power_save"
        self.vm.reboot()  # a NetworkManager that was just installed does not take the cards
        before = self.vm.ssh(look, timeout=300)
        self.check("the card saves power before", "Power save: on" in before.stdout, before.stdout + before.stderr)
        self.run("nothing without the approval", f"{T} apply --user dev --preset none --enable wifi-full-power --yes", (3,))
        self.run("apply", f"{T} apply --user dev --preset none --enable wifi-full-power --approve always-on --yes", must=True)
        self.vm.reboot()
        after = self.vm.ssh(look, timeout=300)
        self.check("the card does not save power after the restart", "Power save: off" in after.stdout, after.stdout + after.stderr)
        self.run("rollback", "t3ossimilator rollback --all --yes", must=True)
        self.vm.reboot()
        again = self.vm.ssh(look, timeout=300)
        self.check("the card saves power again after the rollback", "Power save: on" in again.stdout, again.stdout + again.stderr)

    def slim(self) -> None:
        extra = {"apt": "DEBIAN_FRONTEND=noninteractive apt-get install -y cups modemmanager thunderbird popularity-contest >/dev/null 2>&1",
                 "pacman": "pacman -S --noconfirm --needed cups modemmanager system-config-printer >/dev/null 2>&1"}
        self.run("add packages to remove", extra[self.family], must=True)
        files, packages = self.snapshot()
        listed = self.run("slim lists candidates", f"{T} slim --user dev --preset minimal --json", must=True)
        found = {c["id"]: c for c in json.loads(listed.stdout)["candidates"]}
        self.check("it finds printing and modem", {"printing", "modem"} <= set(found), str(found.keys()))
        self.check("slim removed nothing", self.snapshot()[1] == packages)
        goes = found["printing"]["goes"]
        base = f"{T} apply --user dev --preset none --yes"
        self.run("removal without approval is left out", f"{base} --slim printing", (3,))
        self.check("the packages are still there", packages <= self.snapshot()[1])
        self.run("removal with one name missing is left out", f"{base} --slim printing --approve-removals {','.join(goes[1:])}", (3,))
        self.check("still there", packages <= self.snapshot()[1])
        protected = {"apt": ["openssh-server", "systemd", "python3", "sudo", "libc6"], "pacman": ["openssh", "systemd", "python", "sudo", "glibc"]}[self.family]
        for name in protected:
            r = self.vm.ssh(f"{base} --slim {name} --approve-removals {name}")
            self.check(f"{name} is protected, whatever is approved", r.returncode == 1 and ("protected" in r.stderr or "refuses" in r.stderr), r.stdout[-500:] + r.stderr)
        self.check("nothing went", packages <= self.snapshot()[1])
        self.run("approved removal", f"{base} --slim printing --approve-removals {','.join(goes)}", must=True)
        now = self.snapshot()[1]
        self.check("exactly the approved packages went", packages - now == set(goes), f"{packages - now} vs {goes}")
        self.check("SSH still works", self.vm.ssh("true", user="dev").returncode == 0)
        self.run("rollback installs them again", "t3ossimilator rollback --all --yes", must=True)
        self.compare(files, packages)

    def guided(self) -> None:
        """As a person does it: `curl ... | sh` over SSH, the password of sudo, questions, and `confirm` from a second connection."""
        extra = {"apt": "DEBIAN_FRONTEND=noninteractive apt-get install -y cups >/dev/null 2>&1; systemctl stop cups.service cups.socket cups.path; sleep 2", "pacman": "pacman -S --noconfirm --needed cups >/dev/null 2>&1"}
        self.run("add packages to remove", extra[self.family], must=True)
        self.vm.ssh("mkdir -p /srv/release")
        for source, place in (("/dist/t3ossimilator", "t3ossimilator"), ("/dist/SHA256SUMS", "SHA256SUMS"), ("/site/install.sh", "install.sh")):
            self.vm.copy(Path(source), f"/srv/release/{place}")
        files, packages = self.snapshot()
        line = "curl -fsSL file:///srv/release/install.sh | T3OSSIMILATOR_FROM=file:///srv/release sh"
        password = ("[Pp]assword", "dev-password\n")

        def session(name: str, command: str, answers: list, code: int) -> str:
            began, terminal = time.time(), self.vm.terminal(command)
            got = terminal.talk([password, *answers])
            (self.out / f"{len(self.results):02}-{re.sub(r'[^a-z0-9]+', '-', name.lower())}.log").write_text(terminal.all)
            self.check(f"{name} ({time.time() - began:.0f} s)", got == code, f"exit {got}, wanted {code}\n{terminal.all[-2500:]}")
            return " ".join(terminal.all.split())

        def same(name: str) -> None:
            now, have = self.snapshot()
            self.check(name, (now, have) == (files, packages), "\n".join([f"{files.get(p)}  ->  {now.get(p)}" for p in sorted({*files, *now}) if files.get(p) != now.get(p)] + sorted(have ^ packages)))

        text = session("Enter at every question", line, [("", "\n")], 0)
        self.check("it says that nothing was changed", "Nothing was changed." in text, text[-1500:])
        same("no file and no package changed")
        text = session("Ctrl-C at a question", line, [("Number", "\x03")], 130)
        self.check("it says that it stopped", "Stopped." in text, text[-1500:])
        same("again no file and no package changed")
        self.check("the download is gone", not self.vm.ssh("find /tmp -maxdepth 1 -name 'tmp.*' -user dev").stdout.strip())

        # Minimal without its packages, and some modules that need an approval. One of them gets a no.
        modules = iter(["base-tools", "awake", "crash-restart", "sudo-nopasswd", "ssh-keys-only", "firewall"])
        names = [m["id"] for m in json.loads(self.vm.ssh(f"{T} modules --json").stdout)["modules"]]
        refused = []

        def accept(seen: str) -> str:
            if "restarts, for:" in seen:
                refused.append("restarts")
                return "n\n"
            return "y\n"
        questions = [("Number", "1\n"), ("A number turns it on or off", lambda _: f"{names.index(n) + 1}\n" if (n := next(modules, "")) else "\n"),
                     ("Accept this", accept), ("Look for packages and services", "y\n"), ("Remove these", lambda seen: "y\n" if "cups" in seen else "n\n"),
                     ("Turn this service off", "n\n"), ("Show each changed file", "y\n"), ("Make these changes", "y\n")]
        text = session("choose, approve and apply", line, questions, 3)
        self.check("the refused risk was asked about", refused == ["restarts"], text[:3000])
        self.check("it says how to keep the SSH settings", "sudo t3ossimilator confirm` there" in text and "come back after 5 minutes" in text, text[-1500:])
        self.check("the guard runs", self.vm.ssh("systemctl is-active t3ossimilator-guard.timer").stdout.strip() == "active")
        self.check("sshd refuses passwords", "no" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)
        rules = self.vm.ssh("nft list table inet t3os").returncode == 0
        self.check("the firewall is on, or ufw was there", rules != (self.distro == "omarchy"))
        self.check("the refused module was left out", self.vm.ssh("grep -rl kernel.panic /etc/sysctl.d/90-t3os* /etc/sysctl.d/91-t3os* 2>/dev/null").stdout == "")
        self.check("the approved package went", "cups" not in self.snapshot()[1])
        self.run("confirm from a new connection", "sudo t3ossimilator confirm", user="dev")
        self.check("the guard is off", self.vm.ssh("systemctl is-active t3ossimilator-guard.timer").stdout.strip() != "active")
        text = session("the questions again keep the choices", "sudo t3ossimilator", [("", "\n")], 0)
        self.check("there is nothing to change", "Nothing to change." in text, text[-1500:])
        self.vm.reboot()
        self.run("verify after the restart", "t3ossimilator verify")
        session("rollback asks and undoes", "sudo t3ossimilator rollback", [("Undo them", "y\n")], 0)
        self.compare(files, packages)
        self.check("sshd allows passwords again", "yes" in self.vm.ssh("sshd -T | grep -i ^passwordauth").stdout)

    def main(self) -> int:
        try:
            self.prepare()
            getattr(self, self.scenario)()
        except Failed as name:
            print(f"stopped at: {name}", flush=True)
        except Exception as error:  # noqa: BLE001 - the report needs every reason
            self.check("the test itself", False, repr(error))
        finally:
            (self.out / "journal.log").write_text(self.vm.ssh("journalctl -b --no-pager -p warning | tail -n 200", timeout=30).stdout)
            self.vm.stop()
        bad = [r for r in self.results if not r["ok"]]
        (self.out / "results.json").write_text(json.dumps({"distro": self.distro, "scenario": self.scenario, "program": PROGRAM, "checks": self.results}, indent=1))
        owner = os.stat(self.out.parent)  # the container is root, and the person who runs the tests is not
        for path in (self.out, *self.out.iterdir()):
            os.chown(path, owner.st_uid, owner.st_gid)
        print(f"== {self.distro} {self.scenario}: {len(self.results) - len(bad)} of {len(self.results)} checks passed", flush=True)
        return 1 if bad else 0


# Talks to the MCP server as Claude Code does: a screen, a browser, a click, a picture.
AGENT = r'''
import base64, json, os, subprocess, time
env = {**os.environ, "CLAUDE_CODE_SESSION_ID": "11111111-2222-3333-4444-555555555555"}
p = subprocess.Popen(["python3", "/usr/local/lib/t3os/desktop_mcp.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
def send(**m): p.stdin.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n"); p.stdin.flush()
n = 0
def call(method, **params):
    global n; n += 1
    send(id=n, method=method, params=params)
    while True:
        r = json.loads(p.stdout.readline())
        if r.get("id") == n: return r
def tool(name, **a):
    r = call("tools/call", name=name, arguments=a)
    assert "error" not in r and not r["result"].get("isError"), r
    return r["result"]["content"]
call("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "test", "version": "1"})
send(method="notifications/initialized")
names = [t["name"] for t in call("tools/list")["result"]["tools"]]; print(names)
print(tool("screen_info")[0]["text"])
shell = subprocess.run(["bash", "-c", "echo $DISPLAY"], env={**env, "BASH_ENV": "/usr/local/lib/t3os/agent-shell.sh", "T3OS_AGENT": "claude"}, capture_output=True, text=True).stdout.strip()
assert shell.startswith(":1"), "the shell has no screen: " + shell
open("/tmp/page.html", "w").write("<title>refit test</title><body style='background:#0a5'><h1>agent screen</h1>")
print(tool("open_url", url="file:///tmp/page.html"))
for _ in range(30):
    time.sleep(1); w = tool("windows")[0]["text"]
    if "refit test" in w: break
print(w); assert "refit test" in w
time.sleep(2)
png = base64.b64decode(next(c["data"] for c in tool("screenshot") if c["type"] == "image"))
open("/tmp/agent.png", "wb").write(png)
tool("click", x=400, y=400); tool("type_text", text="hello")
print("AGENT-OK", len(png))
'''

if __name__ == "__main__":
    sys.exit(Test(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 2222).main())
