#!/usr/bin/env python3
"""Rebuilds src/t3ossimilator/payload/t3os from the pinned t3os release.

  tools/sync_upstream.py            download, verify, write the payload and the lock
  tools/sync_upstream.py --check    the same, but only compare (CI)
  tools/sync_upstream.py --tarball FILE   use a local copy of the release asset

The payload holds files of pingdotgg/t3os (MIT). Most are byte for byte the same. A few need
small changes to run on other distributions. Those are PATCHES below: each one names the exact
text that it replaces, so a new upstream release that changes this text fails here and not on
somebody's PC. docs/upstream.patch shows all of them as one diff.
"""
import argparse
import difflib
import hashlib
import io
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = ROOT / "src/t3ossimilator/payload/t3os"
LOCK = ROOT / "src/t3ossimilator/data/upstream.lock.json"
DIFF = ROOT / "docs/upstream.patch"

VERSION = "0.0.9"
COMMIT = "2b17de38f45af57be3c2e8f70dbcfa25ea952628"
URL = f"https://github.com/pingdotgg/t3os/releases/download/v{VERSION}/t3os.tar.gz"
SHA256 = "63e9c5e9b88e728c9fe035f71e848f36e03e580a5d42b3c0cc5e0dc1bbd74627"

R = "stick/root/"
# path in the release -> path in the payload
FILES = {"LICENSE": "LICENSE", "bin/t3os-doctor": "usr/local/bin/t3os-doctor",
         "stick/install-linux-user.sh": "usr/local/share/t3os/install-linux-user.sh"}
FILES.update({R + p: p for p in """
etc/apt/apt.conf.d/53t3os-apps
etc/apt/apt.conf.d/55t3os-lock
etc/apt/preferences.d/no-snapd
etc/modprobe.d/90-t3os-mt7925.conf
etc/security/limits.d/90-t3os.conf
etc/systemd/logind.conf.d/90-t3os.conf
etc/systemd/sleep.conf.d/90-t3os.conf
etc/systemd/system/t3os-firewall.service
etc/systemd/system/t3os-kernel-check.service
etc/systemd/system/t3os-vm-power-key.service
etc/systemd/system/hw-watchdog-load.service
etc/systemd/user/t3os-display.service
etc/systemd/user/t3os-panel.service
etc/systemd/user/t3os-space-.slice.d/90-limit.conf
etc/systemd/user/t3os-spaced.service
etc/systemd/user/t3os-wm.service
etc/t3os/firewall.nft
etc/tmpfiles.d/90-t3os-battery.conf
etc/tmpfiles.d/t3os-spaces.conf
etc/tmux.conf
etc/udev/rules.d/90-t3os-apple-ssd.rules
etc/xdg/t3os/Xresources
etc/xdg/t3os/openbox-menu.xml
etc/xdg/t3os/tint2rc
usr/local/bin/google-chrome
usr/local/bin/t3os-space
usr/local/lib/t3os/agent-shell.sh
usr/local/lib/t3os/desktop_mcp.py
usr/local/lib/t3os/panel
usr/local/lib/t3os/wait_button.py
usr/local/sbin/t3os-kernel-check
usr/local/share/applications/com.google.Chrome.desktop
usr/local/share/applications/t3os-chrome.desktop
usr/local/share/dbus-1/services/org.freedesktop.portal.Desktop.service
usr/local/share/fonts/t3os/IBMPlexSansCondensed-Medium.ttf
usr/local/share/fonts/t3os/OFL-IBMPlexSansCondensed.txt
usr/local/share/fonts/t3os/OFL-SpecialGothicExpandedOne.txt
usr/local/share/fonts/t3os/SpecialGothicExpandedOne-Regular.ttf
usr/local/share/themes/t3os/openbox-3/close.xbm
usr/local/share/themes/t3os/openbox-3/iconify.xbm
usr/local/share/themes/t3os/openbox-3/max.xbm
usr/local/share/themes/t3os/openbox-3/max_toggled.xbm
usr/local/share/themes/t3os/openbox-3/themerc
""".split()})

DONE_CONDITION = """# Not during first boot: a restart in the middle of a package install can break the system.
# Builds from before 0.0.1 have the second file.
ConditionPathExists=|/var/lib/t3os/done
ConditionPathExists=|/var/lib/t3box/done
"""

# payload path -> (why, [(old, new), ...]). Each old text must be there exactly once.
PATCHES = {
    "etc/systemd/system/hw-watchdog-load.service": (
        "no first boot here, so no done stamp; state lives with t3ossimilator", [
            (DONE_CONDITION, ""),
            ("find /var/lib/t3os -maxdepth", "find /var/lib/t3ossimilator -maxdepth"),
            ("touch /var/lib/t3os/watchdog-try", "touch /var/lib/t3ossimilator/watchdog-try"),
            ("rm -f /var/lib/t3os/watchdog-try", "rm -f /var/lib/t3ossimilator/watchdog-try")]),
    "etc/systemd/system/t3os-firewall.service": (
        "`nft destroy` needs nftables 1.0.7; Ubuntu 22.04 has 1.0.2", [
            ("ExecStop=/usr/sbin/nft destroy table inet t3os", "ExecStop=/usr/sbin/nft delete table inet t3os")]),
    "etc/t3os/firewall.nft": (
        "`nft destroy` needs nftables 1.0.7; declaring the table first makes `delete` safe", [
            ("destroy table inet t3os\n", "table inet t3os {}\ndelete table inet t3os\n"),
            ("# ufw stays off. It does not cover the ports that Docker publishes.",
             "# t3ossimilator installs this only when no other firewall is active.")]),
    "etc/systemd/user/t3os-display.service": (
        "-rendernode needs TigerVNC 1.14; Ubuntu 22.04 and 24.04 and Debian 12 have older ones", [
            ("gpu=$(ls /dev/dri/renderD* 2>/dev/null | head -n 1); \\",
             "gpu=$(ls /dev/dri/renderD* 2>/dev/null | head -n 1); \\\n"
             "  /usr/bin/Xvnc -help 2>&1 | grep -qi rendernode || gpu=; \\")]),
    "usr/local/bin/t3os-space": (
        "older systemd-run and TigerVNC; sharing screens on the tailnet is opt-in", [
            ("KEEP_MAX = 3  #", """SETTINGS = "/etc/t3os/settings"


def supports(*argv: str, word: str) -> bool:
    \"\"\"Whether this program's help names an option. Older releases lack some of them.\"\"\"
    try:
        out = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return word.lower() in (out.stdout + out.stderr).lower()


def shared_on_tailnet() -> bool:
    \"\"\"t3ossimilator shares screens over Tailscale only when the owner asked for it.\"\"\"
    with contextlib.suppress(OSError), open(SETTINGS) as f:
        return "T3OS_SHARE_SCREENS=1" in f.read().split()
    return False


NO_EXPAND = supports("systemd-run", "--help", word="--expand-environment")  # systemd 254
SYSTEMD = re.search(r"\\d+", subprocess.run(["systemctl", "--version"], capture_output=True, text=True).stdout)
# ExitType=cgroup came with systemd 250. Before it, this keeps what the first process started.
EXIT_TYPE = "ExitType=cgroup" if SYSTEMD and int(SYSTEMD[0]) >= 250 else "RemainAfterExit=yes"
RENDER_NODE = supports("Xvnc", "-help", word="rendernode")  # TigerVNC 1.14
KEEP_MAX = 3  #"""),
            ("""    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", "--expand-environment=no",
""", """    if not NO_EXPAND:
        argv = tuple(arg.replace("$", "$$") for arg in argv)
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect",
                    *(["--expand-environment=no"] if NO_EXPAND else []),
"""),
            ('"--property=ExitType=cgroup"]', 'f"--property={EXIT_TYPE}"]'),
            ('*(["-rendernode", gpu[0]] if gpu else [])', '*(["-rendernode", gpu[0]] if gpu and RENDER_NODE else [])'),
            ("    threading.Thread(target=SPACES.keep_shared, daemon=True).start()\n",
             "    if shared_on_tailnet():\n        threading.Thread(target=SPACES.keep_shared, daemon=True).start()\n")]),
    "usr/local/bin/google-chrome": (
        "Arch Linux has Chromium in its own repositories, and Chrome only in the AUR", [
            ('exec /usr/bin/google-chrome-stable "$@"',
             'for browser in google-chrome-stable chromium chromium-browser; do\n'
             '  [ ! -x "/usr/bin/$browser" ] || exec "/usr/bin/$browser" "$@"\ndone\n'
             'echo "google-chrome: no Chrome or Chromium is installed" >&2\nexit 127')]),
    "etc/xdg/t3os/tint2rc": (
        "this PC is not a t3os install, so its menu does not carry that name", [
            ("button_text = t3os\n", "button_text = menu\n")]),
    "etc/xdg/t3os/openbox-menu.xml": (
        "this PC is not a t3os install, so its menu does not carry that name", [
            ('label="t3os"', 'label="agent screens"'), ("click t3os in the bar", "click menu in the bar")]),
    "usr/local/lib/t3os/panel": (
        "ImageMagick 6 has no `magick`; no t3os artwork, so the background is a plain color", [
            ("art=/usr/local/share/t3os\n",
             "command -v magick >/dev/null || magick() { convert \"$@\"; } # ImageMagick 6\n"),
            ("""elif [ "$1" = main ]; then
  # The version and the name of this PC, in the color that stick/desktop.sh got.
  image=$cache/main.png
  color=$(cat "$conf/color" 2>/dev/null)
  release=$(/usr/local/lib/t3os/release 2>/dev/null)
  magick "$art/desktop.png" -gravity north -font "$art/../fonts/t3os/IBMPlexSansCondensed-Medium.ttf" \\
    -undercolor '#26242b' -pointsize 24 -fill white -annotate +0+492 "$release" \\
    -fill "${color:-white}" -annotate +0+534 "$(uname -n)" "png:$image.$$" && mv -f "$image.$$" "$image"
else
  image=$art/desktop.png
fi
feh --no-fehbg --bg-fill "$image"
""", """else
  image=
fi
if [ -n "$image" ]; then feh --no-fehbg --bg-fill "$image"; else xsetroot -solid '#26242b'; fi
""")]),
    "usr/local/sbin/t3os-kernel-check": (
        "the t3os command is not installed here", [
            ("run t3os guide catches on this PC, also over SSH, or give an agent this link:", "give an agent this link:")]),
}


def read_release(tarball: bytes) -> dict:
    files = {}
    with tarfile.open(fileobj=io.BytesIO(tarball)) as tar:
        for member in tar:
            if member.isfile():
                files[member.name.partition("/")[2]] = (tar.extractfile(member).read(), member.mode)
    return files


def build(tarball: bytes):
    if hashlib.sha256(tarball).hexdigest() != SHA256:
        sys.exit("sync: the release tarball does not have the pinned hash")
    release = read_release(tarball)
    if f"commit={COMMIT}" not in release["VERSION"][0].decode():
        sys.exit("sync: the release was built from another commit")
    out, entries, diff = {}, {}, []
    for source, path in sorted(FILES.items(), key=lambda item: item[1]):
        data, mode = release[source]
        entry = {"source": source, "sha256": hashlib.sha256(data).hexdigest(), "mode": "755" if mode & 0o100 else "644"}
        if path in PATCHES:
            why, edits = PATCHES[path]
            text = data.decode()
            for old, new in edits:
                if text.count(old) != 1:
                    sys.exit(f"sync: {path}: this text is there {text.count(old)} times, not once:\n{old}")
                text = text.replace(old, new)
            diff += difflib.unified_diff(data.decode().splitlines(True), text.splitlines(True),
                                         f"a/{source}", f"b/{source}")
            data = text.encode()
            entry.update(patched=why, payload_sha256=hashlib.sha256(data).hexdigest())
        out[path] = data
        entries[path] = entry
    every = sorted(p for p in release if p.startswith(R))
    lock = {"project": "https://github.com/pingdotgg/t3os", "version": VERSION, "tag": f"v{VERSION}", "commit": COMMIT,
            "license": "MIT", "asset": URL, "asset_sha256": SHA256, "files": entries,
            "not_used": [p[len(R):] for p in every if p not in FILES]}
    return out, json.dumps(lock, indent=1, ensure_ascii=False) + "\n", "".join(diff)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--tarball", type=Path)
    args = parser.parse_args()
    tarball = args.tarball.read_bytes() if args.tarball else urllib.request.urlopen(URL, timeout=60).read()
    files, lock, diff = build(tarball)
    wanted = {PAYLOAD / p: d for p, d in files.items()} | {LOCK: lock.encode(), DIFF: diff.encode()}
    if args.check:
        stale = [str(p.relative_to(ROOT)) for p, d in wanted.items() if not p.exists() or p.read_bytes() != d]
        stale += [str(p.relative_to(ROOT)) for p in PAYLOAD.rglob("*") if p.is_file() and p not in wanted]
        if stale:
            sys.exit("sync: not what the pinned release gives:\n  " + "\n  ".join(stale))
        print(f"sync: {len(files)} files match t3os {VERSION} ({COMMIT[:7]})")
        return
    for path, data in wanted.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    print(f"sync: wrote {len(files)} files of t3os {VERSION}, {len(PATCHES)} of them patched")


if __name__ == "__main__":
    main()
