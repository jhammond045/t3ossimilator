#!/usr/bin/env bash
# Downloads the source packages of a live USB image, for whoever gives the image to others (see THIRD_PARTY.md).
#   live/sources.sh <image.iso> <folder>       about 1.5 GB
#   live/sources.sh --list <image.iso>         only lists them
set -euo pipefail
list=""; [[ ${1:-} != --list ]] || { list=1; shift; }
iso=$(realpath "${1:?the image}"); out=${2:-}
[[ -n $list || -n $out ]] || { echo "usage: live/sources.sh [--list] IMAGE [FOLDER]" >&2; exit 1; }
root=$(cd "$(dirname "$0")/.." && pwd)
[[ -z $out ]] || { mkdir -p "$out"; out=$(realpath "$out"); }
docker run --rm -e LIST="$list" -e OWNER="$(id -u):$(id -g)" -v "$iso:/image.iso:ro" -v "$root/live:/live:ro" ${out:+-v "$out:/out"} t3ossimilator-bench bash -euc '
  source /live/pin.env
  mkdir /tmp/l; xorriso -osirrox on -indev /image.iso -extract /licenses /tmp/l >/dev/null 2>&1
  cut -f3,4 /tmp/l/packages.tsv /tmp/l/boot-loaders.tsv | sort -u >/tmp/wanted
  if [[ -n $LIST ]]; then cat /tmp/wanted; exit; fi
  rm -f /etc/apt/sources.list.d/*
  for a in "debian trixie" "debian trixie-updates" "debian-security trixie-security"; do set -- $a
    echo "deb-src [check-valid-until=no] https://snapshot.debian.org/archive/$1/$SNAPSHOT $2 main non-free-firmware"; done >/etc/apt/sources.list
  apt-get -qq update; cd /out
  while IFS=$(printf "\t") read -r name version; do apt-get -qq source --download-only "$name=$version" || echo "MISSING $name $version" | tee -a MISSING.txt; done </tmp/wanted
  sha256sum -- *.dsc *.tar.* *.diff.gz 2>/dev/null >SHA256SUMS || true
  chown -R "$OWNER" /out'
