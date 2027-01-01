# Security choices

The standard preset leaves sudo, SSH, the firewall and AppArmor policy unchanged. Full selects the corresponding modules. They wait for separate approvals. Use `t3ossimilator modules` to review risks and `plan --diff` to inspect changes. Approvals in the config apply to later runs too.

## Access to the PC

| Module and approval | What changes | What to check |
|---|---|---|
| `sudo-nopasswd` • `security-sudo` | The selected account can run any command as root without a password. | Any program running as that user can do the same. A web page that tricks an agent can put the entire PC at risk. |
| `ssh-keys-only` • `security-ssh` | Disables password and keyboard-interactive SSH authentication. | Test your key first. The module checks for a non-comment entry in `~/.ssh/authorized_keys` and checks sshd settings. It cannot tell whether your key works. Unlike the upstream no-root-login policy, this drop-in leaves `PermitRootLogin` alone. |
| `firewall` • `security-firewall` | Adds nftables rules for incoming and forwarded traffic. Public TCP includes detected SSH ports. Public UDP defaults to 41641. | Private IPv4 ranges, IPv6 unique local addresses and Tailscale can reach every port, including development servers. The module skips detected firewalls such as ufw, firewalld and some existing nftables rules. Check custom rules yourself. |
| `userns` • `security-userns` | Relaxes AppArmor restrictions on unprivileged user namespaces where Ubuntu provides the switch (23.10 and later). | Playwright and Electron can use browser sandboxes. Other local programs also gain access to more kernel functionality and possible bugs. |

**Keep your current SSH session open.** Starting with the first guarded step, you normally have five minutes to test a new connection and run `sudo t3ossimilator confirm` there. Otherwise a transient systemd timer requests rollback of that run’s SSH and firewall changes. It does not survive a restart. `apply --guard SECONDS` changes the delay. Zero disables it. See [Recovery](RECOVERY.md) if access fails.

## Screens and network access

- Agent screens share one user account. Agents can read each other’s files and the account’s logins. Claude Code and Codex have their own permission controls. Check them separately. A new Codex desktop MCP block sets `default_tools_approval_mode = "approve"` for that server.
- The `screens` module adds the account to existing `render`, `video` and `kvm` groups for graphics and virtualization. These grant additional device access. Membership in `docker` also grants broad privileges. The program never adds it.
- `network-exposure` covers three choices. The `mdns` module advertises `<name>.local` so neighbors can find the PC without its IP address. The other two require explicit [options](CONFIG.md) and default to off.
- `screens.share_on_tailnet = true` shares the main screen through Tailscale. A device with access and the VNC password can watch and control it. `t3code.lan = true` makes T3 Code reachable on the LAN and increases exposure beyond the local machine.

## Power and restarts

`always-on` allows changes to sleep and power saving. A closed laptop can get hot and drain its battery. With `restarts`, the `crash-restart` module can reboot after kernel errors or hangs, losing unsaved work. Unlike a fresh unencrypted installation, this leaves disk encryption as configured. You may still need to enter a passphrase after a restart. An unencrypted disk can expose stored logins if stolen.

## Downloads and verification

`remote-installers` allows current installers from other projects to run as the selected account. The program does not pin or verify their changing contents. The agent update timer can fetch updates hourly. The program omits the upstream anonymous install ping and feedback command. Package downloads, time sync and network checks still contact other systems.

`vendor-repos` allows added apt sources for Google, GitHub CLI and Tailscale. They provide system updates and can run package scripts as root. The bundled public keys have these primary fingerprints.

| Source | Fingerprint |
|---|---|
| GitHub CLI | `7F38 BBB5 9D06 4DBC B3D8 4D72 5612 B364 6231 3325` |
| GitHub CLI (expired key also in the keyring) | `2C61 0620 1985 B60E 6C7A C873 23F3 D4EA 7571 6059` |
| Google | `EB4C 1BFD 4F04 2F6D DDCC EC91 7721 F63B D38B 4796` |
| Tailscale | `2596 A99E AAB3 3821 893C 0A79 458C A832 957F 5868` |

For managed home files with a user owner, the writer drops privileges to that user. This limits where it can write through links. The unit suite checks bundled t3os file hashes against `upstream.lock.json`. The separate upstream sync check compares the payload with the pinned source and local edits. Run both [before release](CONTRIBUTING.md).
