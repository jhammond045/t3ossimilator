#!/usr/bin/env bash
# Boots the live USB image in virtual machines and refits disks there. Needs Docker, /dev/kvm and dist/*.iso.
#   tests/vm/run-live.sh [bios] [uefi] [encrypted]
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
images=${IMAGES:-$root/build/images}
(($#)) || set -- bios uefi encrypted
mkdir -p "$root/build/vm-results" "$images"
"$root/tests/vm/images.sh" "$images" debian ubuntu arch
one() {
  # Other work on this PC comes first: wait until the machine fits in the free memory.
  while (($(awk '/^MemAvailable/ { print int($2 / 1024) }' /proc/meminfo) < 3200)); do sleep 15; done
  docker run --rm --device /dev/kvm --tmpfs /tmp -v "$root/tests/vm:/vm:ro" -v "$root/dist:/dist:ro" -v "$images:/images:ro" \
    -v "$root/build/vm-results:/results" --mount type=volume,dst=/work t3ossimilator-bench python3 -u /vm/live.py "$1"
}
export -f one; export root images
printf '%s\n' "$@" | xargs -P "${JOBS:-1}" -I{} bash -c 'one "$1"' _ {}
