# What is inside, and its licenses

t3ossimilator is under the [MIT license](LICENSE). These parts come from others:

| Part | From | License |
|---|---|---|
| `payload/t3os/` | [t3os 0.0.9](https://github.com/pingdotgg/t3os/tree/v0.0.9), © 2026 T3 Tools Inc. | MIT, `payload/t3os/LICENSE` |
| `payload/t3os/usr/local/share/fonts/t3os/IBMPlexSansCondensed-Medium.ttf` | © 2017 IBM Corp., Reserved Font Name "Plex" | SIL OFL 1.1, beside the font |
| `payload/t3os/usr/local/share/fonts/t3os/SpecialGothicExpandedOne-Regular.ttf` | © 2023 The Special Gothic Project Authors | SIL OFL 1.1, beside the font |
| `vendor/tomli/` | [tomli 2.5.0](https://github.com/hukkin/tomli), © 2021 Taneli Hukkinen | MIT, `vendor/tomli/LICENSE` |
| `payload/keys/` | The public signing keys of GitHub CLI, Google Linux packages and Tailscale | Facts for checking signatures, published by their owners for this use |

`data/upstream.lock.json` has the origin and the hash of each file of t3os. A few are changed: `docs/upstream.patch` shows every line.
Some other files (`payload/own/`, `modules.py`) follow ideas and settings of t3os, and the MIT license above covers that too.

**Left out on purpose:** the logo, wallpaper and console art of t3os, its `t3os` command, its feedback, and its install ping.

## What it downloads

These are not part of this project. The PC gets them from their owners, under their own terms, after you approve it:
packages of your distribution; Google Chrome ([terms](https://www.google.com/chrome/terms/)), GitHub CLI and Tailscale from their package sources;
Claude Code ([terms](https://www.anthropic.com/legal/consumer-terms)), Codex, T3 Code, Node, Bun, Playwright and other tools from their installers.
Do not put Chrome or Claude Code into an image that you give to others: their terms do not allow it.

## Names

"t3os", "T3" and "T3 Code" are names of T3 Tools Inc. Ubuntu is a trademark of Canonical Ltd., Debian of Software in the Public Interest, Inc.,
Arch Linux of its owners. This project uses them only to say what it works with. None of them made, checked or support it.
The MIT license of t3os gives no right to its names: if T3 Tools Inc. asks for another project name, this one should change.
