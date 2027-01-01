# Another distribution, or a new module

## A distribution of a family that is here (apt or pacman)

Write one TOML file. While you try it, put it into `/etc/t3ossimilator/distros.d/<ID>.toml`, where `<ID>` is `ID=` from `/etc/os-release`. No rebuild is needed.

```toml
inherits = "ubuntu"            # everything that is not here comes from there
name = "Linux Mint"
tested = ["22"]                # other versions work too, with a note in the plan
protected = ["mint-*"]         # slimming never removes these, on top of the inherited ones

[packages]                     # only the groups that differ
chrome = ["chromium"]

[versions."22".packages]       # only for this version
screens = ["..."]
```

Groups: `base`, `tools`, `dev-needs`, `screens`, `chrome`, `electron`, `rust`, `mdns`, `tailscale`, `firewall`. Packages that the sources do not have are skipped, and the plan names them.
A system whose `ID_LIKE` names a known distribution already works as that one, with the note that nobody tested it.

To send it to this project: move the file to `src/t3ossimilator/data/distros/`, add a column to `data/parity.toml`, an image to `tests/vm/images.sh`
and `IMAGES` in `tests/vm/lifecycle.py`, and run `tests/vm/run.sh <name>:standard <name>:full <name>:slim`. `tested` lists only what passed.

## Another package manager

Write a class in `packages.py` with the methods of `Backend`, and add it to `BACKENDS`. `preview_install` and `preview_remove` must ask the package
manager itself, because slimming trusts them: what they do not name must not go. `install` must never remove, and `remove` must take
only the packages that it was given. Then write its TOML file. Everything else works on `Target` and does not know the distribution.

It needs systemd. Immutable systems such as Fedora Silverblue or NixOS do not fit: this program changes `/etc` and `/usr/local` in place.

## A module

A function in `modules.py` that yields actions:

```python
@module("my-module", "Short title", "What it gives.", "What it costs.", STANDARD, ("always-on",))
def my_module(b: Build):
    yield Install(id="packages", names=["foo"])
    yield File(id="config", path="/etc/foo.conf", content=b"...", foreign="keep")
    yield Unit(id="service", names=["foo.service"])
```

- Every action can say what it would do, do it, and undo it from the journal. Prefer `File`, `Block`, `Json`, `Install` and `Unit` over `Command`.
- A `Command` needs a `test` that is true when it is done, and an `undo`. `online=True` leaves it for the running system when the live USB is used.
- Anything that lowers security, opens a port, runs code from a website or can lose work needs a risk. `RISKS` explains each one to the user.
- Keep what the owner has. `foreign="keep"` leaves a file that is not from this program.
- Add a feature to `data/parity.toml`. `tools/parity.py --check` fails until you do.

Presets for your own PCs are config files: see [Settings](CONFIG.md).

## A new release of t3os

1. Change `VERSION`, `COMMIT` and `SHA256` in `tools/sync_upstream.py`, and run it. It stops if the text that one of our changes replaces is no longer there.
2. Read its changelog and `git diff` of the payload. Run `tools/parity.py`: it names each new file that no feature covers.
3. Decide for each: take it, adapt it, or write in `data/parity.toml` why not.
4. Run the VM tests.
