# Configuration

Guided mode saves your choices in `/etc/t3ossimilator/config.toml`. By default, `apply` also saves new or changed choices there. Use `--no-save-config` to skip that step. Start from the current settings with `t3ossimilator init-config > pc.toml`. It accepts the same configuration flags as `apply`.

Replace `dev` with a regular account that has a login shell. Agents cannot run as root. This example includes **real approvals and removals**. Edit them before applying.

```toml
version = 1
user = "dev"
preset = "standard"           # none, minimal, standard or full
enable = ["swap"]
disable = ["electron-build"]
approve = ["remote-installers", "vendor-repos", "always-on"]

[options.swap]
size_gib = 16

[slim]
remove = ["printing"]         # candidate IDs or package names
disable_services = ["modem"]  # leave packages installed
approve_removals = ["cups", "cups-daemon"]
```

Use `--config FILE` to read another file. Override the account or preset with `--user` or `--preset`. Repeat `--enable`, `--disable` and `--approve` for additional choices. Changing presets retains saved overrides and approvals. Planning rejects unknown settings, modules and risks, and a module listed in both arrays.

## Module options

Put each group in its own table, such as `[options.screens]`. Setting an option does not enable its module.

| Option | Default | Effect |
|---|---|---|
| `base-tools.extra`, `base-tools.skip` | `[]` each | Add or omit packages from the base list |
| `screens.share_on_tailnet` | `false` | Share the main screen through Tailscale on TCP 5999. VNC password in `~/.config/t3os/vnc-password` |
| `screens.memory_max` | `"6G"` | Memory cap per agent screen including its programs |
| `t3code.lan` | `false` | Let other devices on the LAN reach T3 Code |
| `t3code.channel` | `"stable"` | Release channel for the T3 Code installer |
| `firewall.tcp`, `firewall.udp` | `[]`, `[41641]` | Public ports. Detected SSH ports are added to TCP |
| `firewall.trusted` | `[]` | Extra networks allowed to reach every port, for example `"203.0.113.0/24"` |
| `swap.size_gib` | `8` | Swap size in GiB. Requires ext4 or XFS root, no existing swap and 10 GiB left free |
| `awake.keep_lid` | `false` | Omit lid-switch overrides. Sleep targets remain masked |

## Commands

| Command | Root | Behavior |
|---|---|---|
| `guided` or no command | Yes | Ask questions, preview and prompt before applying |
| `plan` | Optional | Preview. Use `--diff` for individual files, `--json` for machine-readable output or `--out FILE` to save a plan |
| `apply` | Yes | Refresh package information and recompute the plan. `--plan FILE` stops on a digest mismatch. `--dry-run` runs plan without requiring root |
| `verify` | Recommended | Check selected modules, services, T3 Code and a screenshot on an agent screen where applicable |
| `status` | For private history | Show run IDs and config location |
| `modules`, `detect`, `parity` | No | List modules and risks, machine details or feature coverage |
| `slim` | Optional | List candidates and services without removing or disabling them |
| `rollback [RUN]` | Yes | Undo recorded changes. Options include `--all`, `--only MODULE,MODULE` and `--force` |
| `confirm` | Yes | Stop the SSH and firewall rollback timer |

Without root, plan may lack history and count files marked “not readable without root” as changes. Use the same privileges for a saved plan and its application when possible. A plan digest covers pending steps and previews. It cannot pin downloads.

Exit codes are `0` for completion, `1` for an error, `2` for actionable changes in a plan, `3` for steps awaiting approval and `4` for a failed verification. A plan with both pending changes and missing approvals returns `2`.

## Repeated runs and removals

- With history available, the plan marks locally changed or deleted managed files, removed blocks and previously enabled services you disabled as `keep` where detected. Review `--reset-drift` with plan first. It allows replacement and saves old file contents.
- JSON merges preserve existing values and add missing items. Deleted JSON files can be recreated. Keep your own shell settings outside marked blocks in `~/.bashrc`. The program can replace the contents of its blocks.
- The limits module skips higher detected sysctl values and checks systemd drop-ins. The PAM file sets fixed soft and hard open-file limits of 65536 and 1048576. Inspect the proposed limits if you already customize them.
- Package installation skips steps whose preview requires removal. Removing a module from the config only stops requesting it. Use `rollback --only MODULE` on the relevant run to undo it.
- Preview with `t3ossimilator plan --slim printing`. Approve the entire removal list, including dependents, in `slim.approve_removals` or with `--approve-removals A,B`. Missing approvals block the package removal. Service changes and other steps can still run.
- `--yes` skips the final question. It grants no [risk approval](SECURITY-CHOICES.md) or package removal permission.
