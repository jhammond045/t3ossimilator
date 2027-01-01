# t3ossimilator (T3OS Assimilator)

Give coding agents their own screens, a browser and development tools on the Linux PC you already have. [t3os](https://github.com/pingdotgg/t3os) erases the disk when it installs. This independent project brings its 0.0.9 setup to Debian 13, Ubuntu 22.04, Arch Linux and Omarchy 4 in place.

> [!WARNING]
> **You are about to lobotomize a perfectly good Linux install.**
> It used to sleep when you closed the lid. Now it could spend the night compiling Chromium in your backpack.
> With passwordless sudo, an agent can also delete your backup if it can reach it.
>
> **Make a backup you can restore. Disconnect it.** Version 0.1 is new. Testing took place in virtual machines only, never on real hardware. The Omarchy VM ran Arch with Omarchy packages, without the full desktop. Nobody signed in to any service during testing.
> Read the [disclaimer](docs/DISCLAIMER.md) and [test scope](docs/TESTED.md) before you start.

Use a spare PC you can reach at the keyboard. Avoid production servers, shared workstations and any PC you can’t afford to take offline. Even the smallest preset writes system-wide settings for Claude Code and Codex. The installer never repartitions or formats a disk or replaces the kernel or boot loader.

## Look first

You need x86-64, systemd, Python 3.10 or newer and a regular user account. Budget about 2–10 GB of free space depending on the modules, plus any swap file. On Arch and Omarchy, update the whole system first. The tool avoids partial upgrades.

Preview the default plan without root. Exit code 2 means there are changes to review.

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh -s -- plan
```

Both one-liners run [this shell script](site/install.sh). It downloads the latest regular release, checks the program against the same release’s `SHA256SUMS`, then runs it. That catches corruption. Someone who replaces both files can make them match. To check a hash you obtained independently, set `T3OSSIMILATOR_SHA256` in the environment of `sh`.

## Install

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh
```

Guided mode uses sudo, refreshes package lists on Debian and Ubuntu, asks about modules and approvals, then shows the plan. Review it before you say yes. Sign in to the tools yourself afterward.

You can also download `t3ossimilator` from [Releases](https://github.com/jhammond045/t3ossimilator/releases), check it against `SHA256SUMS` and run it directly.

```sh
chmod +x t3ossimilator
./t3ossimilator plan --diff
sudo ./t3ossimilator
```

There’s a Debian package, an Arch PKGBUILD and a [reproducible build](docs/CONTRIBUTING.md#build) too.

## Choose a preset

| Preset | What it selects |
|---|---|
| `minimal` | Command-line tools, higher file limits, agent instructions, hardware checks and fixes, and clock synchronization |
| `standard` (default) | Minimal plus agent screens, a browser, Claude Code, Codex, T3 Code, development tools, updates, network repair and changes to sleep, Wi-Fi and temporary storage |
| `full` | Standard plus Tailscale, local discovery, IPv4 preference, performance and battery settings, crash recovery and optional security changes |
| `none` | Start empty and select modules with `--enable` |

Run `t3ossimilator modules` for the details. [Compare all features by distribution](docs/PARITY.md).

Standard leaves sudo, SSH, firewall and AppArmor policy alone. Screens still share one account and can add it to device groups. Full **selects** the security modules. Each needs approval before it runs.

Guided mode asks about pending risks. In scripts, repeat `--approve` for each one you accept. For example, preview the effect of allowing the PC to stay awake with `t3ossimilator plan --approve always-on`. The other approvals are `remote-installers`, `vendor-repos`, `restarts`, `network-exposure`, `security-sudo`, `security-ssh`, `security-firewall` and `security-userns`. Unapproved steps wait. Other steps can proceed. **Saved approvals carry forward.** Read the [security choices](docs/SECURITY-CHOICES.md).

## What’s missing

Of 39 t3os features, 33 or 34 are covered, depending on the distribution. This is what you don’t get.

| Gap | Where | What it means |
|---|---|---|
| Separate disk volumes for `/home` and T3 Code’s data | Everywhere | Your disk keeps its layout. A full `/home` can stop T3 Code. Git worktrees aren’t free copies on ext4. |
| Newer kernel with an automatic fallback | Debian, Ubuntu | You keep your kernel. Very new hardware may need a newer one from Debian backports or Ubuntu’s `linux-generic-hwe-22.04`. |
| `t3os` command | Everywhere | No release notices, known-problems guide or feedback command. Its update steps assume a PC that t3os installed. The read-only `t3os-doctor` is included. |
| Google Chrome | Arch | You get Chromium. Chrome is only in the AUR. |
| Graphics card support on agent screens | Ubuntu 22.04 | Its TigerVNC is too old, so screens draw on the processor. |
| Swap file | Btrfs systems | The swap module skips Btrfs, where a swap file blocks snapshots. |

The t3os USB installer and its look are left out on purpose. Nothing tells you about a new t3ossimilator version either. Run the one-line installer again to get the latest release.

Real hardware, encrypted, LVM and RAID disks, a full Omarchy desktop and signing in to services are [untested](docs/TESTED.md#what-was-not-tested). [See every feature and difference](docs/PARITY.md).

## Check access and undo changes

If SSH or firewall settings change, keep your session open. Test a **new SSH connection** and run `sudo t3ossimilator confirm` there. By default a timer attempts to undo those changes after five minutes. **It does not survive a restart.**

```sh
sudo t3ossimilator verify
sudo t3ossimilator status
sudo t3ossimilator rollback        # latest run with changes left to undo
```

Use `sudo t3ossimilator rollback --all` to work backward through all runs. Tools and logins in your home folder stay. Packages may have changed or disappeared from repositories. [Recovery](docs/RECOVERY.md) covers interrupted runs, lost SSH access and using `recover.sh` from any Linux live USB.

## Slim down

```sh
sudo t3ossimilator slim
```

This lists candidates, signs of use and dependent packages. It removes nothing. Choose removals in guided mode or [configure them](docs/CONFIG.md). Every package in the proposed removal needs approval. Protected packages include core boot, network, SSH, sudo, login and container components, detected remote access tools and packages selected by modules. Check for anything you rely on that detection could miss.

## Repeat the setup on another PC

Copy `/etc/t3ossimilator/config.toml` to the next PC as `pc.toml`. Check the account, approvals and removal list. Install the CLI there or use the downloaded executable with `./` before its name. Make a fresh plan on that machine.

```sh
t3ossimilator plan --config pc.toml --out plan.json
sudo t3ossimilator apply --config pc.toml --plan plan.json --yes
sudo t3ossimilator verify
```

Read the plan before running the second line. The second command skips the final question. If the plan digest changes, apply stops. Review a new plan with sudo if file permissions hid details. Run apply again to check for outstanding work. [Configuration](docs/CONFIG.md) explains how local edits affect the next run.

[Home page](https://jhammond045.github.io/t3ossimilator/) · [Contribute](docs/CONTRIBUTING.md) · [Add a module or distribution](docs/EXTENDING.md) · [Report a security issue](SECURITY.md) · [Upstream changes](docs/upstream.patch) · [MIT license](LICENSE) · [Third-party licenses](THIRD_PARTY.md)
