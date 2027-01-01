# Contributing

Keep examples generic. Leave private machine names, addresses and keys out of the repository. A unit test catches some of them. See [Extending](EXTENDING.md) for new distributions, modules and upstream updates.

## Build

From a Git checkout with Python 3.10 or newer, run

```sh
python3 tools/build.py
tools/reproduce.sh
```

The first command writes the standalone program, a `.deb`, a `PKGBUILD` and `SHA256SUMS` to `dist/`. The second builds twice and compares the bytes. The Python program needs no extra Python packages to build or run. Use the same commit and archive timestamp when comparing builds.

## Test

Run the unit tests without root. They use test fixtures and leave the installed system alone. The sync check downloads the pinned upstream source for comparison.

```sh
PYTHONPATH=tests/unit python3 -m unittest discover -s tests/unit
python3 tools/sync_upstream.py --check && python3 tools/parity.py --check
```

Test system changes in disposable VMs. Never test on a PC you depend on. Build first, then run the scenarios you need.

```sh
tests/vm/run.sh debian:standard debian:full debian:guided debian:slim debian:wifi ubuntu:standard arch:standard omarchy:standard
```

You need Docker and `/dev/kvm`. Allow at least 9 GB of free disk and roughly 3 GB of memory per job. The runner defaults to two jobs. Use `JOBS=1` for one at a time.

The suite starts fresh VMs from distribution images. The Omarchy fixture uses Arch with Omarchy packages, without a full desktop. Scenarios exercise installation, reboots, a real browser on an agent screen and rollback. The rollback comparison looks at packages and files under `/etc` and home directories, with exclusions for package scripts and application data. Tests do not sign in to services.

Generate [the test report](TESTED.md) from actual results with `python3 tests/vm/report.py`. Never enter results by hand.

## Release

1. Update `src/t3ossimilator/__init__.py` and [the changelog](../CHANGELOG.md).
2. Run all tests, including VM scenarios, on the release commit. Run `python3 tests/vm/report.py`.
3. Build and compare the artifacts with a second build on another PC.
4. Tag the commit `v<version>`. Sign the tag if you have a key. Push the tag to trigger `.github/workflows/release.yml`.
5. Compare the draft release’s `SHA256SUMS` with yours. Publish a regular release. The one-line installer skips prereleases.

## Home page and installer

Set the repository’s Pages source to **GitHub Actions**. For a public repository, `.github/workflows/pages.yml` publishes `site/` on relevant pushes to `main` or a manual run. In a fork, update the addresses in `site/` and the [README](../README.md).

To try `site/install.sh` against your own build, serve the artifacts locally and request a plan. Exit code 2 means changes are pending.

```sh
python3 -m http.server -d dist 8000 --bind 127.0.0.1 &
server_pid=$!
sleep 1
T3OSSIMILATOR_FROM=http://127.0.0.1:8000 sh site/install.sh plan || test "$?" -eq 2
kill "$server_pid"
```
