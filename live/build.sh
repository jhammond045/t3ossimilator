#!/usr/bin/env bash
# Builds the live USB image, dist/t3ossimilator-live-<version>-amd64.iso. The same sources give the same bytes.
# Needs Docker. Everything happens in a container, and nothing is installed or mounted on this PC.
#   live/build.sh [--firmware] [--output FILE]
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
output="" firmware=""
while (($#)); do case $1 in
  --firmware) firmware=1; shift ;;
  --output) output=$2; shift 2 ;;
  *) echo "usage: live/build.sh [--firmware] [--output FILE]" >&2; exit 1 ;;
esac; done
[[ -s $root/dist/t3ossimilator ]] || python3 "$root/tools/build.py"
version=$(python3 "$root/dist/t3ossimilator" --version | sed 's/^t3ossimilator \([^,]*\),.*/\1/')
[[ -n $output ]] || output=$root/dist/t3ossimilator-live-$version${firmware:+-firmware}-amd64.iso
docker image inspect t3ossimilator-bench >/dev/null 2>&1 || docker build -q -t t3ossimilator-bench "$root/tests/vm" >/dev/null
mkdir -p "$(dirname "$output")"
# SYS_ADMIN: the builder mounts /proc inside its own container. It gets no device of this PC, and no EFI variables.
docker run --rm --cap-add SYS_ADMIN --security-opt apparmor=unconfined --security-opt seccomp=unconfined \
  -e VERSION="$version" -e FIRMWARE="$firmware" -e NAME="$(basename "$output")" -e OWNER="$(id -u):$(id -g)" \
  -v "$root/live:/live:ro" -v "$root/dist/t3ossimilator:/t3ossimilator:ro" -v "$(cd "$(dirname "$output")" && pwd):/out" \
  --tmpfs /sys/firmware -v t3ossimilator-debs:/debs --mount type=volume,dst=/build t3ossimilator-bench bash /live/inside.sh
