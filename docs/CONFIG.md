# Settings: /etc/t3ossimilator/config.toml

The guided mode and `apply` write this file. `t3ossimilator init-config` prints one to start from, and takes the same options as `apply`.

```toml
version = 1
user = "dev"                  # the account that agents run as. Never root
preset = "standard"           # none, minimal, standard or full
enable = ["swap"]             # modules on top of the preset
disable = ["electron-build"]  # modules to leave out
approve = ["remote-installers", "vendor-repos", "always-on"]   # risks that you accept

[options.swap]
size_gib = 16

[slim]
remove = ["printing"]         # candidates of `t3ossimilator slim`, or package names
disable_services = ["modem"]  # services to turn off. They stay installed
approve_removals = ["cups", "cups-daemon"]   # every package that may go, with all that depend on it
```

Unknown settings, modules and risks are errors, so a typing mistake cannot pass as "off".

## Options

| Setting | Default | Meaning |
|---|---|---|
| `base-tools.extra`, `.skip` | `[]` | Packages to add to the list of tools, or to leave out |
| `screens.share_on_tailnet` | `false` | Your devices in Tailscale can watch and use the screens. They need the VNC password in `~/.config/t3os/vnc-password` |
| `screens.memory_max` | `"6G"` | The most memory that one agent's screen and its programs can use |
| `t3code.lan` | `false` | T3 Code listens on your network, and not only on this PC |
| `t3code.channel` | `"stable"` | The release channel of T3 Code |
| `firewall.tcp`, `.udp` | `[]`, `[41641]` | More ports that are open from everywhere. All SSH ports are always open |
| `firewall.trusted` | `[]` | More networks that may reach everything, such as `"203.0.113.0/24"` |
| `swap.size_gib` | `8` | Size of the swap file |
| `awake.keep_lid` | `false` | Leave the lid switch as it is |

Write them as `[options.<module>]`.

## Commands

| Command | Root | Changes something |
|---|---|---|
| `plan` | no | no. `--diff` shows each file, `--json` is for programs, `--out FILE` saves it |
| `apply` | yes | yes. `--plan FILE` stops if the changes are not the saved ones. `--dry-run` is `plan` |
| `verify` | better with | no. Checks every module, and the running screens, T3 Code and services |
| `status`, `modules`, `detect`, `parity` | no | no |
| `slim` | no | no |
| `rollback [RUN]` | yes | yes. `--all`, `--only MODULE,MODULE`, `--force` |
| `confirm` | yes | keeps new SSH and firewall settings |

Without root, `plan` cannot read some files. It then says "not readable without root" and counts them as a change.

Exit codes: `0` done, `1` error, `2` changes are pending (`plan`), `3` something needs your approval and was left out, `4` a check failed (`verify`).

## Rules that always hold

- **A file that you changed after a run stays.** The plan says `keep`. `--reset-drift` replaces it, with a backup.
- **A file or block that you removed after a run stays away.** The same for a service that you turned off.
- **Settings are added, not replaced.** In JSON files and your `.bashrc`, your own values win.
- **Limits are only raised.**
- **An install never removes a package.** If it would, the step is left out, and the plan says why.
- **Taking a module out of the config does not undo it.** Use `rollback --only <module>` for that.
- `--yes` answers only "Make these changes?". It approves no risk and no removal.
