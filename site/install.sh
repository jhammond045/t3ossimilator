#!/bin/sh
# Downloads t3ossimilator, checks it, and starts it. Before your yes, it only refreshes the package lists of Debian and Ubuntu.
#
#   curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh                 questions, a preview, then your yes
#   curl -fsSL https://jhammond045.github.io/t3ossimilator/install.sh | sh -s -- plan      only shows what would change. No root
#
# What follows `--` goes to the program: `apply --preset standard --approve always-on --yes`, `slim`, ...
# T3OSSIMILATOR_VERSION=0.1.0    that release instead of the newest
# T3OSSIMILATOR_SHA256=...       stop if the program does not have this hash. It can come from a place that you trust more
# T3OSSIMILATOR_FROM=URL         another place for the two files `t3ossimilator` and `SHA256SUMS`
#
# The download is deleted at the end. After your yes, the program puts a copy of itself in /usr/local/bin, so that you can undo the run later.
set -eu

fail() { printf 'install.sh: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

fetch() { # <url> <file>
  if have curl; then curl -fsSL --retry 3 --connect-timeout 20 -o "$2" "$1"
  else wget -q --tries=3 --timeout=20 -O "$2" "$1"; fi
}

# A function, and called in the last line: half a download of this script does nothing.
main() {
  releases=https://github.com/jhammond045/t3ossimilator/releases
  [ "$(uname -s)" = Linux ] || fail "this is for an installed Linux. Here is $(uname -s)"
  [ "$(uname -m)" = x86_64 ] || fail "only 64-bit Intel and AMD PCs work. Here is $(uname -m)"
  have curl || have wget || fail "curl or wget is missing. Install one of them first"
  have sha256sum || fail "sha256sum is missing. It is in the package coreutils"
  have python3 || fail "Python 3.10 or newer is missing. Install python3 (Debian, Ubuntu) or python (Arch Linux) first"
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || fail "Python 3.10 or newer is needed. Here is $(python3 --version 2>&1)"

  if [ -n "${T3OSSIMILATOR_FROM:-}" ]; then from=${T3OSSIMILATOR_FROM%/}
  elif [ -n "${T3OSSIMILATOR_VERSION:-}" ]; then from=$releases/download/v${T3OSSIMILATOR_VERSION#v}
  else from=$releases/latest/download; fi

  folder=$(mktemp -d)
  trap 'rm -rf "${folder:?}"' EXIT
  trap 'exit 130' HUP INT TERM
  echo "Downloading t3ossimilator from $from" >&2
  for name in t3ossimilator SHA256SUMS; do
    fetch "$from/$name" "$folder/$name" || fail "cannot download $from/$name"
  done
  wanted=$(awk '$2 == "t3ossimilator" { print $1 }' "$folder/SHA256SUMS")
  is=$(sha256sum <"$folder/t3ossimilator" | cut -d' ' -f1)
  [ -n "$wanted" ] || fail "SHA256SUMS does not name the program. Nothing was started"
  [ "$is" = "$wanted" ] || fail "the download is damaged or was changed: its SHA-256 is $is, and not $wanted. Nothing was started"
  [ -z "${T3OSSIMILATOR_SHA256:-}" ] || [ "$is" = "$T3OSSIMILATOR_SHA256" ] || fail "its SHA-256 is $is, and you asked for $T3OSSIMILATOR_SHA256. Nothing was started"
  echo "SHA-256 is right: $is" >&2

  # These only read, so they need no root.
  root=sudo
  case "${1:-}" in plan | modules | detect | parity | -h | --help | --version) root="" ;; esac
  [ "$(id -u)" != 0 ] || root=""
  [ -z "$root" ] || have sudo || fail "this needs root, and there is no sudo. Run it as root"

  # With `curl | sh`, the input is this script. Questions need the terminal.
  code=0
  if [ -t 0 ]; then $root python3 "$folder/t3ossimilator" "$@" || code=$?
  elif (: </dev/tty) 2>/dev/null; then $root python3 "$folder/t3ossimilator" "$@" </dev/tty || code=$?
  elif [ $# -gt 0 ]; then $root python3 "$folder/t3ossimilator" "$@" </dev/null || code=$?
  else fail "there is no terminal for the questions. To only look: sh -s -- plan. Without questions: sh -s -- apply --help"; fi
  exit "$code"
}

main "$@"
