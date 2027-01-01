# Build, test, release

## Build

```sh
python3 tools/build.py          # dist/: the program, .deb, PKGBUILD, SHA256SUMS
live/build.sh                   # dist/: the live USB image (Docker)
python3 tools/build.py          # again, so that SHA256SUMS has the image too
```

The program needs only Python 3.10 to build and to run. The same commit gives the same bytes: `tools/reproduce.sh` builds twice and compares.

## Test

```sh
PYTHONPATH=tests/unit python3 -m unittest discover -s tests/unit      # seconds, no root, changes nothing
python3 tools/sync_upstream.py --check && python3 tools/parity.py --check
tests/vm/run.sh debian:standard debian:full debian:slim ubuntu:standard arch:standard omarchy:standard
tests/vm/run-live.sh bios uefi encrypted
```

The VM tests need Docker, `/dev/kvm`, 9 GB of free disk and 3 GB of memory for each job. They make a fresh virtual machine from the distribution's own cloud image,
run the program there as a user would, restart it, drive a real browser on an agent screen, and compare every file in `/etc` and the home folders after the rollback.
Never try changes on a PC that you need.

`python3 tests/vm/report.py` writes `docs/TESTED.md` from the results. Do not write a result by hand.

## Release

1. A new moment in `live/pin.env`, for Debian's security fixes. A new version in `src/t3ossimilator/__init__.py` and `CHANGELOG.md`.
2. All tests, also the VM tests, on the commit that you release. `tests/vm/report.py`.
3. Build, and compare with a second build on another PC.
4. Sources for the GPL parts of the image: `live/sources.sh dist/*.iso sources/`.
5. Push the tag `v<version>`. `.github/workflows/release.yml` builds everything and makes a **draft** release. Compare its `SHA256SUMS` with yours, add the sources, and publish it.
   It must be a normal release and not a pre-release: the one-line installer takes the newest normal one. Sign the tag if you have a key.

## The home page and the one-line installer

`site/` is the home page, with `install.sh`. `.github/workflows/pages.yml` publishes it from `main`, and only when the repository is public. In the repository's settings, "Pages" needs "GitHub Actions" as
its source. In a fork, change the address in `site/` and `README.md`. To try the script against your own build:

```sh
python3 -m http.server -d dist 8000 &
T3OSSIMILATOR_FROM=http://127.0.0.1:8000 sh site/install.sh plan
```

Keep this project generic: no names, addresses or keys of anybody's machines. A unit test looks for some.
