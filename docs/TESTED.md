<!-- Made by tests/vm/report.py from the results of the last run. Do not edit. -->
# What was tested

Each row is a fresh virtual machine, made from the cloud image of the distribution itself. `tests/vm` has the code.
All tests ran with the program `t3ossimilator` with the SHA-256 `badca497fe6fa96df15b4b8d358bf8638d724719e34c7f6615338c5d850c98c4`.


| System | Test | Checks that passed |
|---|---|---|
| Debian 13 | standard | 30 of 30 |
| Debian 13 | full | 26 of 26 |
| Debian 13 | guided | 28 of 28 |
| Debian 13 | wifi | 8 of 8 |
| Debian 13 | slim | 23 of 23 |
| Ubuntu 22.04 | standard | 30 of 30 |
| Ubuntu 22.04 | full | 26 of 26 |
| Ubuntu 22.04 | guided | 28 of 28 |
| Ubuntu 22.04 | wifi | 8 of 8 |
| Ubuntu 22.04 | slim | 23 of 23 |
| Arch Linux | standard | 30 of 30 |
| Arch Linux | full | 26 of 26 |
| Arch Linux | guided | 28 of 28 |
| Arch Linux | wifi | 8 of 8 |
| Arch Linux | slim | 23 of 23 |
| Omarchy packages on Arch Linux | standard | 30 of 30 |
| Omarchy packages on Arch Linux | full | 22 of 22 |
| Omarchy packages on Arch Linux | guided | 28 of 28 |
| Omarchy packages on Arch Linux | wifi | 8 of 8 |
| Omarchy packages on Arch Linux | slim | 23 of 23 |

## What each test does

- **standard**: The standard preset from start to end: the plan changes nothing; apply; `verify`; a second apply changes nothing; restart; a browser on an agent's screen, driven through the MCP server as Claude Code does it; T3 Code answers on this PC only; local changes stay; rollback gives back every file in `/etc`, `/usr/local` and the home folder, and every package.
- **full**: The security choices: nothing without its approval; sudo, sshd, firewall and sleep settings do what they say; an unconfirmed change goes back by itself; a new connection confirms; restart; without a key, password logins stay; rollback.
- **guided**: The one-line installer and the guided mode, typed at a terminal over SSH with the password of sudo: Enter at every question changes nothing; Ctrl-C changes nothing; chosen modules, one refused risk, one package removal; the message about `confirm`, and `confirm` from a second connection; a second time keeps the choices; restart; rollback. The installer took the program from a local folder.
- **wifi**: Wi-Fi power saving is off after the change and on again after the rollback, with simulated cards: with NetworkManager connected on Ubuntu, and without it on the others.
- **slim**: Slimming: candidates with all that depends on them; no removal without each name; SSH, systemd, Python, sudo and libc are refused even with an approval; exactly the approved packages go; rollback brings them and their settings back.

## What was not tested

- **Real hardware.** So: GPU drivers, laptops with a battery, lids, Wi-Fi, hardware watchdogs, processor speed, the two device fixes.
- **A full Omarchy install.** Its packages, its package source, ufw, snapper and compressed swap were there, and its graphical session, disk encryption and boot loader were not.
- **PCs with a desktop that somebody uses.** The agent screens do not touch it, but nobody watched both at once.
- **Logins.** Claude Code, Codex, T3 Code and Tailscale were installed and started, and nobody signed in.
- **Ubuntu 24.04 and later, Debian 12, and everything that is based on a supported system.** The program runs there and says that nobody tested it.
- **Disks with encryption, LVM or RAID.** The program does not look at how the disk is made, apart from swap on Btrfs.
