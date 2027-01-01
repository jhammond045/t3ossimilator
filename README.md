# t3ossimilator (T3OS Assimilator)

[t3os](https://github.com/pingdotgg/t3os) turns a spare Linux box into a dedicated host for coding agents like Claude Code, Codex, and T3 Code. The catch is that its installer wipes the disk. t3ossimilator brings the same 0.0.9 setup to an existing Debian 13, Ubuntu 22.04, Arch Linux, or Omarchy 4 install in place, leaving your partitions, kernel, and boot loader alone.

Once it is set up, each agent session gets its own virtual screen with a browser it can look at and click through, while your own desktop stays untouched. Claude Code, Codex, T3 Code, and the usual dev tools are wired up with notes describing what is on the box, and a watchdog restarts networking if the link drops. File watch limits go up, and if you approve keeping the machine awake, long jobs keep running after you walk away.

> [!WARNING]
> **You are about to lobotomize a perfectly good Linux install.**
> A laptop that used to sleep when you closed the lid can now spend the night compiling Chromium in your backpack. If you turn on passwordless sudo, an agent can do anything root can do, including wiping a backup that is still plugged in or reachable on the network.
>
> **Make a backup you can restore, then disconnect it.** Version 0.1.0 is new and has only gone through 20 virtual machine runs, never on real hardware. The Omarchy tests ran Arch with Omarchy packages without the full desktop. Nobody signed in to any service, and encrypted, LVM, and RAID disks have not been tested. Read the [disclaimer](docs/DISCLAIMER.md) and [test report](docs/TESTED.md) before starting.

Run this on a spare PC whose keyboard you can reach. Keep it off production servers, shared workstations, and anything you cannot afford to knock offline. Even the smallest preset writes system-wide settings for Claude Code and Codex.

## Look first, then install

You need an x86-64 machine with systemd, Python 3.10 or newer, and a regular user account. Plan for 2 to 10 GB of free disk space depending on the modules you pick, plus room for a swap file if you enable one. On Arch and Omarchy, run a full system update first because this tool avoids partial upgrades.

Start with a harmless preview. It needs no root access, changes nothing, and exits with code 2 when there are changes waiting to be reviewed:

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh -s -- plan
```

When you are ready for guided setup:

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh
```

Guided mode asks for sudo, refreshes package lists on Debian and Ubuntu, walks through modules and risk approvals, and shows the full plan before touching anything. Sign in to the tools yourself afterward.

Both commands run [site/install.sh](site/install.sh). It downloads the latest regular release and checks the file against that release's `SHA256SUMS`. That catches a corrupted download, though anyone who can replace the binary on the server can replace the checksum file beside it. If you want to verify a hash you got independently, set `T3OSSIMILATOR_SHA256` in the environment of `sh`.

You can also grab `t3ossimilator` straight from [Releases](https://github.com/jhammond045/t3ossimilator/releases), verify `SHA256SUMS` yourself, and run it locally:

```sh
chmod +x t3ossimilator
./t3ossimilator plan --diff
sudo ./t3ossimilator
```

A Debian package, an Arch PKGBUILD, and a [reproducible build](docs/CONTRIBUTING.md#build) are available as well.

## Presets and approvals

Four presets control what gets selected. Run `t3ossimilator modules` for the full breakdown, or check the [distribution comparison](docs/PARITY.md).

- `minimal` gives you the baseline CLI tools, higher file limits, clock sync, hardware checks, and system-wide agent notes, without installing any agents or virtual screens.
- `standard` is the default. It adds the virtual screens, browser, dev tools, and the agents themselves (Claude Code, Codex, and T3 Code), along with automatic updates, network repair, and tweaks for sleep, Wi-Fi power saving, and `/tmp`. It leaves sudo, SSH, your firewall, and AppArmor alone, though agent screens still share one user account and can add it to device groups.
- `full` turns the box into an unattended host by adding Tailscale, local discovery, IPv4 preference, performance and battery settings, crash recovery, and the optional security modules.
- `none` starts blank so you can turn on individual modules with `--enable`.

Selecting a risky module only queues it. Every risk needs its own approval before it runs, and passing `--yes` only skips the final confirmation prompt. Guided mode walks through each pending risk interactively. In scripts, repeat `--approve` for each risk you accept, such as `t3ossimilator plan --approve always-on` to preview keeping the machine awake.

Unapproved steps wait while the rest of the plan proceeds. Once an approval is saved in the config, later runs remember it. Run `t3ossimilator modules` for the list of risk flags, and read [the security choices](docs/SECURITY-CHOICES.md) before turning any of them on.

## What’s missing

Depending on the distribution, 33 or 34 of 39 t3os features are covered ([full comparison](docs/PARITY.md)). Keeping your existing install means living with a few real differences:

- Separate disk volumes for `/home` and T3 Code's data are skipped everywhere because the disk keeps its existing layout. A full `/home` can stall T3 Code, and git worktrees on ext4 duplicate files on disk.
- Debian and Ubuntu stay on their own kernels with no automatic fallback to a newer one, since pulling a kernel from another release can leave a machine that will not boot. Very new hardware may still need a newer kernel from Debian backports or Ubuntu's `linux-generic-hwe-22.04`.
- The `t3os` command is left out everywhere, so there are no release notices, known-problems guide, or feedback command. Its updater assumes a genuine t3os install, and its feedback and install ping belong to upstream. The read-only `t3os-doctor` is still included.
- Arch Linux installs Chromium because Google Chrome is only in the AUR and this tool avoids building AUR packages.
- Ubuntu 22.04 draws agent screens on the CPU because its TigerVNC package is too old for GPU acceleration.
- The swap module skips Btrfs systems because a swap file blocks snapshots there.

The t3os USB installer and console branding are left out on purpose, and nothing notifies you when a new version of t3ossimilator comes out (re-run the installer whenever you want the latest release). Real hardware, encrypted, LVM, and RAID disks, a full Omarchy desktop, and signing in to services remain [untested](docs/TESTED.md#what-was-not-tested).

## Confirming access, rollback, and slimming

If SSH or firewall settings change, leave your current terminal open, open a **new SSH connection**, and run `sudo t3ossimilator confirm` from the new one. If you don't, a five-minute timer tries to roll those changes back on its own, whether or not you are locked out. That timer disappears if the machine restarts, leaving unconfirmed settings in place, so either confirm from a new connection or wait for the rollback to finish before you reboot.

```sh
sudo t3ossimilator verify
sudo t3ossimilator status
sudo t3ossimilator rollback        # latest run with changes left to undo
```

Add `--all` to walk backward through every run. Rollback undoes recorded files, packages, and services while leaving tools and logins in your home folder intact. Packages can move on or disappear from distro repositories over time, so exact old versions are never guaranteed. For interrupted runs, lost SSH access, or restoring recorded files with `recover.sh` from a Linux live USB, see [the recovery guide](docs/RECOVERY.md).

To see what could be trimmed from an existing install, run `sudo t3ossimilator slim`. It only lists candidate packages, signs of use, and any dependents. Nothing is removed on its own.

You pick removals in guided mode or in [the config file](docs/CONFIG.md), and every package on the removal list needs explicit approval. Core system, boot, network, login, SSH, sudo, and container packages stay protected alongside detected remote-access tools, though you should still scan the list for anything detection missed.

## Repeat the setup on another PC

Copy `/etc/t3ossimilator/config.toml` to the next machine as `pc.toml`, and check the account, approvals, and removal list. Install the CLI there (or run the downloaded binary with `./` in front of it), then build a fresh plan on that PC:

```sh
t3ossimilator plan --config pc.toml --out plan.json
sudo t3ossimilator apply --config pc.toml --plan plan.json --yes
sudo t3ossimilator verify
```

Read the plan before running the second line. Passing `--yes` only skips the final prompt, and `apply` stops if the plan digest changed. If file permissions hid details during a non-root plan, re-run the plan with sudo. See [Configuration](docs/CONFIG.md) for how local edits behave on later runs.

---

An independent project under the [MIT license](LICENSE), with no affiliation with or endorsement from T3 Tools Inc., Canonical, Debian, Arch Linux, Omarchy, Anthropic, OpenAI, or Google.

[Home page](https://jhammond045.github.io/t3ossimilator/) · [Contribute](docs/CONTRIBUTING.md) · [Add a module or distribution](docs/EXTENDING.md) · [Report a security issue](SECURITY.md) · [Upstream changes](docs/upstream.patch) · [Third-party licenses](THIRD_PARTY.md)
