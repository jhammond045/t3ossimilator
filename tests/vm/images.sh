#!/usr/bin/env bash
# Downloads cloud images and compares them with the checksums that their makers publish.
#   images.sh <folder> <debian|ubuntu|arch|omarchy>...
set -euo pipefail
cd "$1"; shift
get() { # <file> <url> <url of the sums> <name in the sums> <tool>
  [[ ! -s $1 ]] || return 0
  curl -fsSL --retry 3 -o "$1.part" "$2"
  local want; want=$(curl -fsSL "$3" | awk -v n="$4" '$2 == n || $2 == "*" n { print $1; exit }')
  [[ -n $want && $("$5" "$1.part" | cut -d' ' -f1) == "$want" ]] || { echo "images: $1 has the wrong checksum" >&2; exit 1; }
  mv "$1.part" "$1"
}
for name; do
  case $name in
    debian) u=https://cloud.debian.org/images/cloud/trixie/latest
      get debian-13.qcow2 $u/debian-13-generic-amd64.qcow2 $u/SHA512SUMS debian-13-generic-amd64.qcow2 sha512sum ;;
    ubuntu) u=https://cloud-images.ubuntu.com/releases/22.04/release
      get ubuntu-22.04.img $u/ubuntu-22.04-server-cloudimg-amd64.img $u/SHA256SUMS ubuntu-22.04-server-cloudimg-amd64.img sha256sum ;;
    arch | omarchy) u=https://geo.mirror.pkgbuild.com/images/latest
      get arch.qcow2 $u/Arch-Linux-x86_64-cloudimg.qcow2 $u/Arch-Linux-x86_64-cloudimg.qcow2.SHA256 Arch-Linux-x86_64-cloudimg.qcow2 sha256sum ;;
  esac
done
