#!/usr/bin/env python3
"""Writes docs/TESTED.md from build/vm-results. Nobody writes a test result by hand."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = {"debian": "Debian 13", "ubuntu": "Ubuntu 22.04", "arch": "Arch Linux", "omarchy": "Omarchy packages on Arch Linux", "live": "Live USB"}
WHAT = {
    "standard": "The standard preset from start to end: the plan changes nothing; apply; `verify`; a second apply changes nothing; restart; a browser on an agent's screen, driven through the MCP server as Claude Code does it; T3 Code answers on this PC only; local changes stay; rollback gives back every file in `/etc`, `/usr/local` and the home folder, and every package.",
    "full": "The security choices: nothing without its approval; sudo, sshd, firewall and sleep settings do what they say; an unconfirmed change goes back by itself; a new connection confirms; restart; without a key, password logins stay; rollback.",
    "wifi": "Wi-Fi power saving is off after the change and on again after the rollback, with simulated cards: with NetworkManager connected on Ubuntu, and without it on the others.",
    "slim": "Slimming: candidates with all that depends on them; no removal without each name; SSH, systemd, Python, sudo and libc are refused even with an approval; exactly the approved packages go; rollback brings them and their settings back.",
    "bios": "BIOS start from USB. The wizard over a serial console, with a second system on another disk. That disk is the same to the last byte afterwards. The refitted system starts, finishes by itself, passes `verify`, and can go back.",
    "uefi": "UEFI start with Secure Boot on. Looking changes no byte of the disk. Scripted plan and apply; a wrong host name stops it; the system starts, finishes, passes `verify`, and can go back.",
    "encrypted": "LUKS with Btrfs subvolumes, as archinstall makes them: a wrong passphrase, the right one, snapshots are not offered, each folder of `fstab` is mounted, apply, a second plan is empty, undo from the stick.",
}


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "build/vm-results"
    results = sorted((json.loads(p.read_text()) for p in folder.glob("*/results.json")), key=lambda r: (list(NAMES).index(r["distro"]), list(WHAT).index(r["scenario"])))
    out = ["<!-- Made by tests/vm/report.py from the results of the last run. Do not edit. -->", "# What was tested", "",
           "Each row is a fresh virtual machine, made from the cloud image of the distribution itself. `tests/vm` has the code.", "",
           "| System | Test | Checks that passed |", "|---|---|---|"]
    programs: dict[str, list] = {}
    for r in results:
        programs.setdefault(r.get("program", ""), []).append(f"{NAMES[r['distro']]} {r['scenario']}")
    for program, tests in programs.items():
        which = "All tests ran" if len(programs) == 1 else f"These ran: {', '.join(tests)}"
        out[4:4] = [f"{which} with the program `t3ossimilator` with the SHA-256 `{program or 'unknown'}`.", ""]
    failed, seconds = [], re.compile(r" \(\d+ s\)$")
    for r in results:
        good = sum(c["ok"] for c in r["checks"])
        out.append(f"| {NAMES[r['distro']]} | {r['scenario']} | {good} of {len(r['checks'])} |")
        failed += [f"- {NAMES[r['distro']]}, {r['scenario']}: {seconds.sub('', c['name'])}" for c in r["checks"] if not c["ok"]]
    if failed:
        out += ["", "**These failed:**", "", *failed]
    out += ["", "## What each test does", ""]
    out += [f"- **{s}**: {text}" for s, text in WHAT.items() if any(r["scenario"] == s for r in results)]
    missing = [f"{NAMES[d]} {s}" for d in ("debian", "ubuntu", "arch", "omarchy") for s in ("standard", "full", "slim") if not any((r["distro"], r["scenario"]) == (d, s) for r in results)]
    out += ["", "## What was not tested", ""]
    if missing:
        out.append(f"- These combinations: {', '.join(missing)}")
    out += [(ROOT / "tests/vm/not-tested.md").read_text().strip()]
    (ROOT / "docs/TESTED.md").write_text("\n".join(out) + "\n")
    print(f"{len(results)} results, {len(failed)} failed checks")


if __name__ == "__main__":
    main()
