# t3ossimilator

Brings the benefits of [t3os](https://github.com/pingdotgg/t3os) to the Linux that you already have. In place: your
system, your files and your security settings stay.

t3os turns a spare PC into a machine for coding agents, and it erases the disk to do that. t3ossimilator gives an
installed Debian, Ubuntu, Arch or Omarchy the same things, one module at a time: private screens that agents can see
and use, Claude Code, Codex and T3 Code, the tools and limits that they need, and a PC that stays awake and repairs
its network. You see every change first, you approve every risk by name, and you can undo every run.

> [!WARNING]
> Version 0.1 is new. It was tested in virtual machines, and not yet on many real PCs. Have a backup.
> An agent with `sudo` can read and change everything on the PC, with this program or without it.

It is an independent project. It is not made, checked or supported by T3 Tools Inc., Canonical, Debian, Arch Linux or Omarchy.

## Start

You need systemd, Python 3.10 or newer, x86-64, and 2 to 10 GB of free disk, depending on the modules.

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh
```

It asks what you want, shows every change, and makes them after your yes. To only look, without root:

```sh
curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh -s -- plan
```

[The script](site/install.sh) downloads the newest release, compares it with its `SHA256SUMS`, and starts it. Both files come from the same release,
so this finds a damaged download, and not a release that somebody replaced. To check against a hash from elsewhere, set `T3OSSIMILATOR_SHA256`.

### Without the script

```sh
chmod +x t3ossimilator
./t3ossimilator plan          # shows what would change. Needs no root and changes nothing
sudo ./t3ossimilator          # asks questions, shows the changes, and makes them after your yes
```

Get the file from a release and compare it with `SHA256SUMS`, or [build it](docs/CONTRIBUTING.md#build): the same commit gives the same bytes.
There is also a `.deb`, a `PKGBUILD`, and a [live USB](docs/LIVE-USB.md) to refit or repair a PC that does not start.

On Arch and Omarchy, update the whole system first. This program never does a partial upgrade.

## What it does

| Preset | You get |
|---|---|
| `minimal` | Command line tools, higher limits, notes for agents, hardware checks. Nothing that runs all the time |
| `standard` | And agent screens, a browser, Claude Code, Codex, T3 Code, dev tools, network repair, a PC that never sleeps |
| `full` | And the security and power choices of t3os: passwordless sudo, SSH with keys only, its firewall, Tailscale, full speed |

`t3ossimilator modules` explains each module and risk. [What you get of t3os](docs/PARITY.md) compares every part, for each
distribution, and names the gaps.

**Nothing risky happens without its name.** Each of these needs its own `--approve`, also with `--yes`:
`remote-installers`, `vendor-repos`, `always-on`, `restarts`, `network-exposure`, `security-sudo`, `security-ssh`, `security-firewall`,
`security-userns`. The standard preset changes no security setting. [Security](docs/SECURITY-CHOICES.md) explains what t3os chose, and what it costs.

## The same result again

The guided mode writes `/etc/t3ossimilator/config.toml`. That file says everything, so you can copy it to the next PC:

```sh
t3ossimilator plan --config pc.toml --out plan.json
sudo t3ossimilator apply --config pc.toml --plan plan.json --yes   # stops if the changes are not the ones in plan.json
sudo t3ossimilator verify
```

Run `apply` again at any time. It changes only what is not right yet. What you changed yourself after a run stays as you
made it, and the plan says so. [All settings](docs/CONFIG.md)

## Remove what you do not use

```sh
sudo t3ossimilator slim       # lists candidates, with everything that depends on them, and signs that you use them
```

It removes nothing by itself. You approve each package by name, and a package that you did not name stops the removal.
The kernel, boot loader, network, SSH, other remote access, login screen, sudo, containers and the programs of the chosen modules are
protected, whatever you approve. Configuration files stay, so a rollback brings the packages back as they were.

## Undo

```sh
t3ossimilator status                  # the earlier runs
sudo t3ossimilator rollback           # undo the last run
sudo t3ossimilator rollback --all     # undo everything
```

When SSH or the firewall changes, the old settings come back after 5 minutes, unless you open a new connection and run
`sudo t3ossimilator confirm`. If the PC does not start at all, [Recovery](docs/RECOVERY.md) has a script that needs only `sh`.

## More

- [Live USB](docs/LIVE-USB.md): refit a system that is not running, also an encrypted one
- [Settings](docs/CONFIG.md), [Recovery](docs/RECOVERY.md), [Security choices](docs/SECURITY-CHOICES.md)
- [What was tested](docs/TESTED.md), and what was not
- [Another distribution, or a new module](docs/EXTENDING.md)
- [Changes that this project makes to files of t3os](docs/upstream.patch)
- [MIT license](LICENSE), and [the licenses of what is inside](THIRD_PARTY.md)

t3ossimilator sends nothing to anybody. It downloads packages and installers from the places that the plan names.
