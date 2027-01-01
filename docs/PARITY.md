<!-- Made by tools/parity.py from src/t3ossimilator/data/parity.toml. Do not edit. -->
# What you get of t3os, for each distribution

Compared with [t3os 0.0.9](https://github.com/pingdotgg/t3os/releases/tag/v0.0.9) (commit `2b17de38f45a`). Each file of its overlay belongs to one row below; a check in CI keeps it that way.

- **same**: the files of t3os, or the same behavior
- **adapted**: the same benefit in another way
- **opt-in**: there, and off until you enable it or accept its risk
- **built in**: the distribution has it by itself
- **–**: does not apply, or is left out on purpose
- **gap**: t3os has it, and this does not

| Part of t3os | Debian 13 | Ubuntu 22.04 | Arch Linux | Omarchy 4 | Module |
|---|---|---|---|---|---|
| [Command line tools for agents](#tools) | same | same | adapted | adapted | `base-tools` |
| [Ghostty and kitty terminals over SSH](#terminals) | adapted | adapted | built in | built in | `base-tools` |
| [More watched files, open files and memory maps](#limits) | adapted | adapted | adapted | adapted | `limits` |
| [Agents know the PC (AGENTS.md, Claude Code and Codex settings)](#notes) | adapted | adapted | adapted | adapted | `agent-notes` |
| [`t3os-doctor`](#doctor) | same | same | same | same | `agent-notes` |
| [A private screen for each agent, with tools to see and use it](#screens) | same | adapted | same | same | `screens` |
| [Watch the screens from other devices over Tailscale](#screens-tailnet) | opt-in | opt-in | opt-in | opt-in | `screens` |
| [Dark apps](#dark) | adapted | adapted | adapted | adapted | `screens` |
| [Google Chrome on the agent screens](#browser) | same | same | adapted | same | `browser` |
| [Claude Code and Codex](#agents) | same | same | same | same | `agents` |
| [Agents update themselves each hour](#agent-updates) | adapted | adapted | adapted | adapted | `agent-updates` |
| [T3 Code server](#t3code) | adapted | adapted | adapted | adapted | `t3code` |
| [Node, Bun, pnpm, uv, Playwright and more, in the home folder](#dev-tools) | same | same | adapted | adapted | `dev-tools` |
| [Build tools for Electron apps](#electron) | same | same | same | same | `electron-build` |
| [Newest GitHub CLI](#gh) | same | same | built in | built in | `github-cli` |
| [Security updates also for the added programs](#app-updates) | same | same | – | – | `app-updates` |
| [No snapd](#no-snapd) | – | opt-in | – | – | `slim` |
| [Never sleeps](#awake) | opt-in | opt-in | opt-in | opt-in | `awake` |
| [Processor at full speed](#performance) | opt-in | opt-in | opt-in | opt-in | `performance` |
| [Battery stops at 80%](#battery) | opt-in | opt-in | opt-in | opt-in | `battery` |
| [Restart after a crash](#crash) | opt-in | opt-in | opt-in | opt-in | `crash-restart` |
| [Repairs the network after an outage](#net) | adapted | adapted | adapted | adapted | `net-watchdog` |
| [Hardware checks, and fixes for known devices](#hardware) | same | same | same | same | `hardware-checks` |
| [Wi-Fi without power saving](#wifi-power) | adapted | adapted | adapted | adapted | `wifi-full-power` |
| [Right clock](#clock) | adapted | adapted | adapted | adapted | `time-sync` |
| [/tmp on the disk](#tmp) | same | built in | same | same | `tmp-on-disk` |
| [Swap](#swap) | opt-in | opt-in | opt-in | built in | `swap` |
| [Separate XFS volumes for /home and T3 Code's data](#disk) | **gap** | **gap** | **gap** | **gap** | – |
| [Newer kernel with an automatic fallback](#kernel) | **gap** | **gap** | built in | built in | – |
| [SSH with keys only](#ssh) | opt-in | opt-in | opt-in | opt-in | `ssh-keys-only` |
| [Firewall](#firewall) | opt-in | opt-in | opt-in | built in | `firewall` |
| [sudo without a password](#sudo) | opt-in | opt-in | opt-in | opt-in | `sudo-nopasswd` |
| [Browser sandboxes work](#userns) | built in | opt-in | built in | built in | `userns` |
| [IPv4 first](#ipv4) | opt-in | opt-in | opt-in | opt-in | `prefer-ipv4` |
| [`NAME.local` on your network](#mdns) | opt-in | opt-in | opt-in | opt-in | `mdns` |
| [Tailscale](#tailscale) | opt-in | opt-in | opt-in | opt-in | `tailscale` |
| [USB stick](#installer) | adapted | adapted | adapted | adapted | `live` |
| [Look of the console and the login](#branding) | – | – | – | – | – |
| [`t3os` command: release news, updates, feedback, and the install ping](#t3os-command) | – | – | – | – | – |

| | same | adapted | opt-in | built in | does not apply | gap |
|---|---|---|---|---|---|---|
| Debian 13 | 11 | 10 | 12 | 1 | 3 | 2 |
| Ubuntu 22.04 | 9 | 11 | 14 | 1 | 2 | 2 |
| Arch Linux | 6 | 12 | 12 | 4 | 4 | 1 |
| Omarchy 4 | 7 | 11 | 10 | 6 | 4 | 1 |

## Gaps

- **Separate XFS volumes for /home and T3 Code's data** (everywhere): An installed disk keeps its layout. So a full /home can stop T3 Code, and worktrees are not free copies on ext4.
- **Newer kernel with an automatic fallback** (Debian 13, Ubuntu 22.04): A kernel from another release can leave a PC that does not start. The PC keeps its kernel. Ubuntu has `linux-generic-hwe-22.04`, Debian has backports.

## Differences, files and tests

<a id="tools"></a>
### Command line tools for agents

The packages have other names on Arch. There is no apt lock to wait for: a second pacman stops at once. For a command over SSH, use a login shell there (`ssh HOST bash -lc 'claude --version'`): the bash of Arch does not read `.bashrc` for it.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/apt/apt.conf.d/55t3os-lock`, `usr/local/lib/t3os/packages.sh`

<a id="terminals"></a>
### Ghostty and kitty terminals over SSH

kitty works. Debian 13 and Ubuntu 22.04 have no Ghostty entry: run `infocmp -x xterm-ghostty | ssh HOST -- tic -x -` once from your computer.

- Tests: none. It needs hardware or accounts that the test machines do not have.
- Files of t3os: `etc/tmpfiles.d/t3os-terminals.conf`

<a id="limits"></a>
### More watched files, open files and memory maps

Only raises a limit. A value that the PC already has higher stays. The crash settings of these files are in "Restart after a crash", and the user namespaces in their own feature.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/sysctl.d/90-t3os.conf`, `etc/security/limits.d/90-t3os.conf`, `etc/systemd/user.conf.d/90-t3os.conf`, `etc/systemd/system.conf.d/90-t3os.conf`

<a id="notes"></a>
### Agents know the PC (AGENTS.md, Claude Code and Codex settings)

The notes are written for the PC: they name only what is there. Settings are merged into an existing file, not replaced. Agents keep their own permission questions unless you turned them off.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/t3os/AGENTS.md`, `etc/claude-code/managed-settings.json`, `etc/codex/hooks.json`, `usr/local/lib/t3os/agent-shell.sh`

<a id="doctor"></a>
### `t3os-doctor`

It also names things that only t3os has, such as its disk layout. `t3ossimilator verify` is the check for this PC.

- Tests: `standard` (tests/vm)

<a id="screens"></a>
### A private screen for each agent, with tools to see and use it

Ubuntu 22.04 has TigerVNC 1.12, so its screens draw without the GPU. Your own desktop is not touched.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/systemd/user/t3os-display.service`, `etc/systemd/user/t3os-wm.service`, `etc/systemd/user/t3os-panel.service`, `etc/systemd/user/t3os-spaced.service`, `etc/systemd/user/t3os-space-.slice.d/90-limit.conf`, `etc/tmpfiles.d/t3os-spaces.conf`, `etc/xdg/t3os/*`, `usr/local/bin/t3os-space`, `usr/local/lib/t3os/desktop_mcp.py`, `usr/local/lib/t3os/panel`, `usr/local/lib/t3os/wait_button.py`, `usr/local/sbin/t3os-desktop-setup`, `usr/local/share/themes/t3os/*`, `usr/local/share/fonts/t3os/*`, `usr/local/share/dbus-1/services/org.freedesktop.portal.Desktop.service`, `etc/tmux.conf`

<a id="screens-tailnet"></a>
### Watch the screens from other devices over Tailscale

t3os shares them by itself. Here: `share_on_tailnet = true`. Without it, use an SSH tunnel.

- Tests: none. It needs hardware or accounts that the test machines do not have.

<a id="dark"></a>
### Dark apps

Only on a PC without a desktop. A desktop keeps its own look.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/gtk-3.0/settings.ini`, `etc/gtk-4.0/settings.ini`, `usr/share/glib-2.0/schemas/90_t3os.gschema.override`

<a id="browser"></a>
### Google Chrome on the agent screens

Arch Linux gets Chromium: Chrome is only in the AUR, and this program does not build AUR packages.

- Tests: `standard` (tests/vm)
- Files of t3os: `usr/local/bin/google-chrome`, `usr/local/share/applications/com.google.Chrome.desktop`, `usr/local/share/applications/t3os-chrome.desktop`
- Needs `--approve`: `vendor-repos`

<a id="agents"></a>
### Claude Code and Codex

From the installers of Anthropic and OpenAI, as in t3os. A Claude Code or Codex that is already there stays.

- Tests: `standard` (tests/vm)
- Needs `--approve`: `remote-installers`

<a id="agent-updates"></a>
### Agents update themselves each hour

An own, shorter updater. It updates only the copies in the home folder, and not the ones of the package manager.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/systemd/user/t3os-update-agents.service`, `etc/systemd/user/t3os-update-agents.timer`, `usr/local/bin/t3os-update-agents`
- Needs `--approve`: `remote-installers`

<a id="t3code"></a>
### T3 Code server

Listens only on the PC itself until you run `t3 up`, or set `lan = true`. t3os opens it to the local network.

- Tests: `standard` (tests/vm)
- Needs `--approve`: `remote-installers`

<a id="dev-tools"></a>
### Node, Bun, pnpm, uv, Playwright and more, in the home folder

The script of t3os. On Arch, the tools that pacman has come from there.

- Tests: `standard` (tests/vm)
- Needs `--approve`: `remote-installers`

<a id="electron"></a>
### Build tools for Electron apps

- Tests: `standard` (tests/vm)

<a id="gh"></a>
### Newest GitHub CLI

The signing keys ship with this program and are not downloaded.

- Tests: `standard` (tests/vm)
- Needs `--approve`: `vendor-repos`

<a id="app-updates"></a>
### Security updates also for the added programs

Uses the daily updater if the PC has it, and does not turn it on. Arch updates everything at once, when you do it.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/apt/apt.conf.d/53t3os-apps`, `etc/needrestart/conf.d/90-t3os.conf`

<a id="no-snapd"></a>
### No snapd

An installed Ubuntu can have snaps in use, such as Firefox. `slim` shows them and asks about each.

- Tests: `slim` (tests/vm)
- Files of t3os: `etc/apt/preferences.d/no-snapd`

<a id="awake"></a>
### Never sleeps

Needs `always-on`. A desktop can still turn off the screen.

- Tests: `standard`, `full` (tests/vm)
- Files of t3os: `etc/systemd/logind.conf.d/90-t3os.conf`, `etc/systemd/sleep.conf.d/90-t3os.conf`, `etc/systemd/system/t3os-vm-power-key.service`
- Needs `--approve`: `always-on`

<a id="performance"></a>
### Processor at full speed

Gives the old setting back when it stops. A power profile of a desktop can win.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/systemd/system/cpu-performance.service`
- Needs `--approve`: `always-on`

<a id="battery"></a>
### Battery stops at 80%

Only on laptops whose driver can do it.

- Tests: none. It needs hardware or accounts that the test machines do not have.
- Files of t3os: `etc/tmpfiles.d/90-t3os-battery.conf`

<a id="crash"></a>
### Restart after a crash

Needs `restarts`: a PC that somebody uses can lose open work.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/systemd/system/hw-watchdog-load.service`
- Needs `--approve`: `restarts`

<a id="net"></a>
### Repairs the network after an outage

An own one, that restarts the network service that the PC has: NetworkManager, systemd-networkd or iwd. It never restarts the PC.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/systemd/system/net-watchdog.service`, `etc/systemd/system/net-watchdog.timer`, `usr/local/sbin/net-watchdog`

<a id="hardware"></a>
### Hardware checks, and fixes for known devices

Each fix is installed only when the PC has that device.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/systemd/system/t3os-kernel-check.service`, `usr/local/sbin/t3os-kernel-check`, `etc/modprobe.d/90-t3os-mt7925.conf`, `etc/udev/rules.d/90-t3os-apple-ssd.rules`

<a id="wifi-power"></a>
### Wi-Fi without power saving

A setting of NetworkManager if the PC has that, and a udev rule if not. t3os does it with networkd-dispatcher. Needs `always-on`, and counts after a restart. Tested with a simulated card, not a real one.

- Tests: `wifi` (tests/vm)
- Files of t3os: `etc/networkd-dispatcher/routable.d/50-t3os-wifi-powersave`
- Needs `--approve`: `always-on`

<a id="clock"></a>
### Right clock

Keeps the time service of the PC and turns one on if there is none. The extra source is added only to chrony.

- Tests: `standard` (tests/vm)
- Files of t3os: `etc/chrony/sources.d/t3os-cloudflare.sources`, `etc/systemd/system/chrony-wait.service.d/90-t3os.conf`, `usr/local/lib/t3os/clock.py`

<a id="tmp"></a>
### /tmp on the disk

- Tests: `standard` (tests/vm)

<a id="swap"></a>
### Swap

A swap file, not a volume. Not on Btrfs, where it blocks snapshots. Omarchy has compressed swap in memory.

- Tests: `full` (tests/vm)
- Files of t3os: `usr/local/lib/t3os/storage.sh`

<a id="disk"></a>
### Separate XFS volumes for /home and T3 Code's data

An installed disk keeps its layout. So a full /home can stop T3 Code, and worktrees are not free copies on ext4.


<a id="kernel"></a>
### Newer kernel with an automatic fallback

A kernel from another release can leave a PC that does not start. The PC keeps its kernel. Ubuntu has `linux-generic-hwe-22.04`, Debian has backports.

- Files of t3os: `etc/apt/apt.conf.d/52t3os-kernel`, `etc/apt/preferences.d/t3os-kernel`, `etc/apt/sources.list.d/t3os-kernel.sources`

<a id="ssh"></a>
### SSH with keys only

Needs `security-ssh` and a key that is already there. Old settings come back unless you confirm from a new connection.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/ssh/sshd_config.d/00-t3os.conf`
- Needs `--approve`: `security-ssh`

<a id="firewall"></a>
### Firewall

Needs `security-firewall`. Stays out when ufw, firewalld or other rules protect the PC, as on Omarchy. Keeps all your SSH ports open, and asks for a confirmation.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/systemd/system/t3os-firewall.service`, `etc/t3os/firewall.nft`
- Needs `--approve`: `security-firewall`

<a id="sudo"></a>
### sudo without a password

Needs `security-sudo`.

- Tests: `full` (tests/vm)
- Needs `--approve`: `security-sudo`

<a id="userns"></a>
### Browser sandboxes work

Only Ubuntu 23.10 and later limit them. Needs `security-userns`.

- Tests: `full` (tests/vm)
- Needs `--approve`: `security-userns`

<a id="ipv4"></a>
### IPv4 first

In the full preset. t3os always does it.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/gai.conf`

<a id="mdns"></a>
### `NAME.local` on your network

Needs `network-exposure`.

- Tests: `full` (tests/vm)
- Needs `--approve`: `network-exposure`

<a id="tailscale"></a>
### Tailscale

Installs it. You sign in yourself: this program never holds a key. Tailscale SSH stays off.

- Tests: `full` (tests/vm)
- Files of t3os: `etc/systemd/system/t3os-tailscale.service`, `usr/local/sbin/t3os-tailscale-join`
- Needs `--approve`: `vendor-repos`

<a id="installer"></a>
### USB stick

The stick of t3os erases the disk. This one refits the system that is there, and the network settings of that system stay.

- Tests: `live` (tests/vm)
- Files of t3os: `etc/systemd/system/t3os-firstboot.service`, `usr/local/sbin/t3os-firstboot`, `etc/cloud/cloud.cfg.d/99-t3os.cfg`, `etc/systemd/system/t3os-wifi.service`, `usr/local/sbin/t3os-wifi`, `usr/local/lib/t3os/release`

<a id="branding"></a>
### Look of the console and the login

Left out on purpose. The PC is not t3os and must not look as if it were.

- Files of t3os: `etc/systemd/system/setvtrgb.service.d/90-t3os.conf`, `etc/t3os/vtrgb`, `etc/update-motd.d/01-t3os`, `usr/local/lib/t3os/console`, `usr/local/share/t3os/desktop.png`

<a id="t3os-command"></a>
### `t3os` command: release news, updates, feedback, and the install ping

Left out on purpose. `t3os update` is for t3os installs, and its feedback goes to people who did not make this. This program sends nothing to anybody.

- Files of t3os: `usr/local/bin/t3os`
