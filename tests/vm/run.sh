#!/usr/bin/env bash
# Runs VM tests in containers. The host needs Docker and /dev/kvm, and nothing is installed on it.
#   tests/vm/run.sh debian:standard ubuntu:standard arch:slim ...
# JOBS at a time (default 2, each with MEMORY MiB and up to 8 GB of disk). Results: build/vm-results/.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
images=${IMAGES:-$root/build/images}
mkdir -p "$root/build/vm-results" "$root/build/vm-work" "$images"
docker image inspect t3ossimilator-bench >/dev/null 2>&1 || docker build -q -t t3ossimilator-bench "$root/tests/vm" >/dev/null
"$root/tests/vm/images.sh" "$images" "${@%%:*}"
# A standard run writes up to 8 GB. Never fill the disk of the PC that runs the tests.
free=$(df --output=avail -BG "$(docker info -f '{{.DockerRootDir}}')" 2>/dev/null | tail -1 | tr -dc 0-9 || true)
jobs=${JOBS:-2}
[[ -z $free ]] || ((free >= 10 * jobs)) || { jobs=1; echo "Only $free GB are free, so the tests run one after the other." >&2; }
[[ -z $free ]] || ((free >= 9)) || { echo "The tests need 9 GB of free disk." >&2; exit 1; }
if printf '%s\n' "$@" | grep -q '^omarchy:' && [[ ! -s $images/omarchy.qcow2 ]]; then
  docker run --rm --device /dev/kvm --tmpfs /tmp -v "$root/tests/vm:/vm:ro" -v "$images:/images" --mount type=volume,dst=/work t3ossimilator-bench python3 -u /vm/make_omarchy.py
fi
one() {
  # Other work on this PC comes first: wait until the machine fits in the free memory.
  local need=$((${MEMORY:-2048} + 1200)) told=
  while (($(awk '/^MemAvailable/ { print int($2 / 1024) }' /proc/meminfo) < need)); do
    [[ -n $told ]] || echo "$1 waits for $need MB of free memory" >&2
    told=1; sleep 15
  done
  docker run --rm --device /dev/kvm --tmpfs /tmp -e MEMORY="${MEMORY:-2048}" \
    -v "$root/tests/vm:/vm:ro" -v "$root/dist:/dist:ro" -v "$root/site:/site:ro" -v "$images:/images:ro" \
    -v "$root/build/vm-results:/results" --mount type=volume,dst=/work t3ossimilator-bench \
    python3 -u /vm/lifecycle.py "${1%%:*}" "${1#*:}"
}
export -f one; export root images
printf '%s\n' "$@" | xargs -P "$jobs" -I{} bash -c 'one "$1"' _ {}
