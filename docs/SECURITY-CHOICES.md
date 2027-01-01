# Security choices

t3os is for a spare PC that holds nothing but agents. It can choose comfort over protection, because the worst case is a new
install. Your PC may hold more. So t3ossimilator keeps your security settings, and offers each choice of t3os on its own.

| t3os does | What you gain | What it costs | Here |
|---|---|---|---|
| `sudo` without a password | Agents install what they need without you | Any program of that user is root. A web page that tricks an agent owns the PC | `sudo-nopasswd`, needs `security-sudo` |
| SSH with keys only, no root login | Nobody can guess a password | A lost key locks you out | `ssh-keys-only`, needs `security-ssh`. Refuses if no key is there. Goes back without your confirmation |
| Its own nftables firewall | A dev server of an agent is not open to the internet | People on your own network can still reach it. It does not replace a stricter firewall | `firewall`, needs `security-firewall`. Stays out if ufw, firewalld or other rules are active |
| No AppArmor limit on user namespaces (Ubuntu 23.10+) | Browser sandboxes of Playwright and Electron work | Kernel bugs behind such namespaces are easier to reach | `userns`, needs `security-userns` |
| Newest installers from websites, as the user | New tools at once | You trust each of those websites, each time | needs `remote-installers` |
| Package sources of Google, GitHub, Tailscale | Updates with the system | Their packages run scripts as root | needs `vendor-repos`. The keys ship with this program |
| Screens over VNC on Tailscale | Watch agents from your laptop | Who has a device in your tailnet and the password uses the screen | off. `share_on_tailnet = true` |
| T3 Code open to the local network | Reach it without Tailscale | More to attack | off. `t3code.lan = true` |
| `<name>.local` | No IP addresses to remember | The network sees the name | `mdns`, needs `network-exposure` |
| Restart after a kernel error or hang | Comes back by itself | Open work is lost | `crash-restart`, needs `restarts` |
| No disk encryption | Starts without a person | Who takes the PC has your logins | not changed. An encrypted disk stays encrypted, and then a restart waits for the passphrase |
| An anonymous ping after the install, and a feedback command | | | not here at all |

## What is the same with both

- The agent's private screens are a convenience, not a wall. All agents run as one user, and can read each other's files and your logins.
- Claude Code and Codex keep their own permission questions, unless you turn them off.
- Members of `docker`, `kvm` and `render` have more rights than others. This program adds the user to `render`, `video` and `kvm` for the screens, and never to `docker`.

## How the program protects itself

- It writes into the home folder with the rights of the user, so a link there cannot point it at a file of the system.
- The keys of package sources are in the program, with known fingerprints: GitHub CLI `7F38 BBB5 9D06 4DBC B3D8 4D72 5612 B364 6231 3325`,
  Google `EB4C 1BFD 4F04 2F6D DDCC EC91 7721 F63B D38B 4796`, Tailscale `2596 A99E AAB3 3821 893C 0A79 458C A832 957F 5868`.
- Each file of t3os has its hash in `upstream.lock.json`, and a build fails if one is different.
- It does not check what `remote-installers` bring. Nobody can: those websites change without a version. This is why it asks.
