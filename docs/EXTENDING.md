# Add a distribution or module

For a custom preset, start with a [config file](CONFIG.md). Unless otherwise indicated, source paths are relative to `src/t3ossimilator/`.

## Add an apt or pacman distribution

Find `ID` in `/etc/os-release`. The detector tries that ID first, then each entry in `ID_LIKE`. A fallback uses the first known definition and adds an untested-combination note.

Try a definition in `/etc/t3ossimilator/distros.d/<ID>.toml`. It takes effect without a rebuild and replaces any bundled definition of that name. This example illustrates inheritance. Replace the sample package list and record only versions you have tested.

```toml
inherits = "ubuntu"
name = "Linux Mint"
tested = ["22"]
protected = ["mint-*"]

[packages]
chrome = ["chromium"]

[versions."22".packages]
screens = ["..."]
```

Package groups and settings inherit by key. Protected patterns extend the parent list. Version-specific packages override whole groups. Unlisted versions can proceed with a note. Review the plan for missing packages. The installer skips unavailable names.

The groups are `base`, `tools`, `dev-needs`, `screens`, `chrome`, `electron`, `rust`, `mdns`, `tailscale` and `firewall`.

To contribute a definition, move it to `src/t3ossimilator/data/distros/`. Add a distribution column to `data/parity.toml`, an image in `tests/vm/images.sh` and an entry in `IMAGES` in `tests/vm/lifecycle.py`. From the repository root, replace `NAME` with the test image ID and run the [VM suite](CONTRIBUTING.md#test).

```sh
tests/vm/run.sh NAME:standard NAME:full NAME:guided NAME:slim
```

List only versions that passed in `tested`.

## Add a package manager

Implement the methods of `Backend` in `packages.py`. Register the class in `BACKENDS` and write its distribution TOML. Use `Target` for system access. Check family-specific branches in modules and the planner when adding a family.

- Ask the package manager for `preview_install` and `preview_remove`. Slimming depends on the complete removal list.
- Ensure `install` cannot remove packages and `remove` accepts only the named set.

The program requires systemd and writes directly to `/etc` and `/usr/local`. This model does not fit systems such as Fedora Silverblue or NixOS.

## Add a module

Define a generator in `modules.py`. The decorator supplies its ID, title, benefit, cost, presets and risks.

```python
@module("my-module", "Short title", "What it gives.", "What it costs.", STANDARD, ("always-on",))
def my_module(b: Build):
    yield Install(id="packages", names=["foo"])
    yield File(id="config", path="/etc/foo.conf", content=b"...", foreign="keep")
    yield Unit(id="service", names=["foo.service"])
```

1. Choose actions that can preview, apply and undo changes from the journal. Prefer `File`, `Block`, `Json`, `Install` and `Unit`. Use `foreign="keep"` to preserve files the program does not manage.
2. Give a `Command` a `test` that succeeds when the work is done and an `undo` command. Document any unavoidable leftovers.
3. Declare risks for reduced security, exposed ports, downloaded code or potential loss of work. Explain each in `RISKS`.
4. Map the module to a feature in `data/parity.toml`. Regenerate with `python3 tools/parity.py`. The check `python3 tools/parity.py --check` rejects missing coverage.

## Update the t3os reference

1. Set `VERSION`, `COMMIT` and `SHA256` in `tools/sync_upstream.py`. Run `python3 tools/sync_upstream.py`. It stops if text targeted by a local change has disappeared.
2. Read the upstream changelog and inspect the payload with `git diff`. Run `python3 tools/parity.py` to find uncovered files.
3. Adopt or adapt each new feature, or explain its omission in `data/parity.toml`.
4. Regenerate the comparison and run the VM tests.
