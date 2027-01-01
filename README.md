# t3ossimilator (T3OS Assimilator)

[t3os](https://github.com/pingdotgg/t3os) turns a spare Linux box into a host for coding agents like Claude Code, Codex, and T3 Code, complete with their own virtual screens, browser, and development tools. The catch is that its installer wipes the disk. t3ossimilator brings the same 0.0.9 setup to an existing Debian 13, Ubuntu 22.04, Arch Linux, or Omarchy 4 install in place, leaving your partitions, kernel, and boot loader alone.

> [!WARNING]
> **You are about to lobotomize a perfectly good Linux install.**
> A laptop that used to sleep when you closed the lid can now spend the night compiling Chromium in your backpack. If you turn on passwordless sudo, an agent can do anything root can do, including wiping a backup that is still plugged in or reachable on the network.
>
> **Make a backup you can restore, then disconnect it.** Version 0.1.0 is new and has only been tested across 20 virtual machine runs, never on real hardware. The Omarchy tests used Arch with Omarchy packages without the full desktop, nobody signed in to any service, and encrypted, LVM, and RAID disks are untested. Read the [disclaimer](docs/DISCLAIMER.md) and [test report](docs/TESTED.md) before starting.

Run this on a spare PC whose keyboard you can reach. Keep it off production servers, shared workstations, and anything you cannot afford to knock offline. Even the smallest preset writes system-wide settings for Claude Code and Codex.

## Look first, then install

You need an x86-64 machine with systemd, Python 3.10 or newer, a regular user account, and about 2 to 10 GB of free disk space depending on the modules you pick (plus room for a swap file if you turn that on). On Arch and Omarchy, run a full system update first, since the tool avoids partial upgrades.

Start with a harmless preview. It needs no root access, changes nothing, and exits with code 2 when there are changes waiting to be reviewed:

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh -s -- plan
```

When you are ready for guided setup:

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh
```

Guided mode asks for sudo, refreshes package lists on Debian and Ubuntu, walks through modules and risk approvals, and shows the full plan before applying anything. Sign in to the tools yourself afterward.

Both commands run [site/install.sh](site/install.sh), which fetches the latest regular release and checks the download against that release's `SHA256SUMS`. Checking against the same release catches a corrupted download, though anyone who can replace the binary on the server can replace the checksum file beside it. To verify a hash you got independently, pass `T3OSSIMILATOR_SHA256` in the environment of `sh`.

You can also grab `t3ossimilator` directly from [Releases](https://github.com/jhammond045/t3ossimilator/releases), verify `SHA256SUMS` yourself, and run it locally:

```sh
chmod +x t3ossimilator
./t3ossimilator plan --diff
sudo ./t3ossimilator
```

A Debian package, an Arch PKGBUILD, and a [reproducible build](docs/CONTRIBUTING.md#build) are available as well.

## Presets and approvals

Four presets control what gets selected. Run `t3ossimilator modules` for the full breakdown, or read the [distribution comparison](docs/PARITY.md).

- `minimal` installs the baseline CLI tools, raises file and watch limits, writes agent instructions, adds hardware checks and device fixes, and sets up clock sync.
- `standard` (the default) adds agent screens, a browser, Claude Code, Codex, T3 Code, development tools, updates, network repair, and changes to sleep, Wi-Fi power saving, and `/tmp`. It leaves sudo, SSH, your firewall, and AppArmor alone, though agent screens still share one user account and can add that account to device groups.
- `full` builds on standard with Tailscale, local discovery, IPv4 preference, performance and battery settings, crash recovery, and the optional security modules.
- `none` starts empty so you can pick individual modules with `--enable`.

Selecting a risky module only queues it. Each risk needs its own approval before it runs, including in `full` and when you pass `--yes`. Guided mode asks about each one; in scripts, repeat `--approve` for every risk you accept (for example, `t3ossimilator plan --approve always-on` previews letting the PC stay awake). The risk flags are `always-on`, `remote-installers`, `vendor-repos`, `restarts`, `network-exposure`, `security-sudo`, `security-ssh`, `security-firewall`, and `security-userns`. Unapproved steps wait while the rest of the plan proceeds, and saved approvals carry over to later runs. Read [the security choices](docs/SECURITY-CHOICES.md) before enabling any of them.

## What’s missing

Depending on the distribution, 33 or 34 of 39 t3os features are covered ([full comparison](docs/PARITY.md)). Keeping your existing install means living with a few real differences:

- Separate disk volumes for `/home` and T3 Code's data are skipped everywhere because the disk keeps its existing layout. A full `/home` can stall T3 Code, and git worktrees on ext4 duplicate files on disk.
- Debian and Ubuntu stay on their own kernels with no automatic kernel fallback, since pulling a kernel from another release can leave a machine that will not boot. Very new hardware may still need a newer kernel from Debian backports or Ubuntu's `linux-generic-hwe-22.04`.
- The `t3os` command is left out everywhere, which means no release notices, known-problems guide, or feedback command. Its update steps assume a PC that t3os installed, and its feedback and install ping belong to upstream. The read-only `t3os-doctor` is still included.
- Arch Linux installs Chromium because Google Chrome is only in the AUR and this tool avoids building AUR packages.
- Ubuntu 22.04 renders agent screens on the CPU because its TigerVNC package is too old for GPU acceleration.
- The swap module skips Btrfs systems because a swap file blocks snapshots there.

The t3os USB installer and console branding are left out on purpose, and nothing notifies you about new t3ossimilator versions (re-run the installer whenever you want the latest release). Real hardware, encrypted, LVM, and RAID disks, a full Omarchy desktop, and signing in to services remain [untested](docs/TESTED.md#what-was-not-tested).

## Confirming access, rollback, and slimming

If SSH or firewall settings change, leave your current terminal open, open a **new SSH connection**, and run `sudo t3ossimilator confirm` from the new one. Otherwise a five-minute timer tries to undo those changes automatically. That timer does not survive a restart, so wait it out before rebooting.

```sh
sudo t3ossimilator verify
sudo t3ossimilator status
sudo t3ossimilator rollback        # latest run with changes left to undo
```

Add `--all` to walk backward through every run. Rollback undoes recorded files, packages, and services, while leaving tools and logins in your home folder intact. Packages can change or disappear from distro repositories over time, so exact old versions are never guaranteed. For interrupted runs, lost SSH access, or restoring recorded files with `recover.sh` from a Linux live USB, see [the recovery guide](docs/RECOVERY.md).

To see what could be trimmed from an existing install, run `sudo t3ossimilator slim`. It only lists candidate packages, signs of use, and dependent packages, and removes nothing on its own. Choose removals in guided mode or in [the config file](docs/CONFIG.md). Every package in a proposed removal needs explicit approval. Core boot, network, SSH, sudo, login, and container packages stay protected, along with detected remote-access tools and packages required by active modules, though it is still worth scanning the list for anything detection missed.

## Repeat the setup on another PC

Copy `/etc/t3ossimilator/config.toml` to the next machine as `pc.toml`, check the account, approvals, and removal list, and either install the CLI there or run the downloaded binary with `./` in front of it. Generate a fresh plan on that PC first:

```sh
t3ossimilator plan --config pc.toml --out plan.json
sudo t3ossimilator apply --config pc.toml --plan plan.json --yes
sudo t3ossimilator verify
```

Read the plan before running the second line. `--yes` only skips the final prompt, and `apply` stops if the plan digest changed. If file permissions hid details during a non-root plan, review a fresh plan with sudo, and run `apply` again to check for remaining work. [Configuration](docs/CONFIG.md) explains how local edits affect later runs.

---

An independent project under the [MIT license](LICENSE), with no affiliation with or endorsement from T3 Tools Inc., Canonical, Debian, Arch Linux, Omarchy, Anthropic, OpenAI, or Google.

[Home page](https://jhammond045.github.io/t3ossimilator/) · [Contribute](docs/CONTRIBUTING.md) · [Add a module or distribution](docs/EXTENDING.md) · [Report a security issue](SECURITY.md) · [Upstream changes](docs/upstream.patch) · [Third-party licenses](THIRD_PARTY.md)
