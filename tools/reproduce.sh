#!/usr/bin/env bash
# Builds everything twice and compares.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d "${TMPDIR:-/tmp}/t3ossimilator.XXXXXX")
trap 'rm -rf "${work:?}"' EXIT
mkdir "$work/a" "$work/b"
python3 "$root/tools/build.py" --out "$work/a" >/dev/null
(umask 077; cd /; TZ=Asia/Tokyo LC_ALL=C python3 "$root/tools/build.py" --out "$work/b" >/dev/null)
diff -r "$work/a" "$work/b" && echo "the program and packages: the same bytes"
