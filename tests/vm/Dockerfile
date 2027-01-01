# Everything that the VM tests and the live image build need, so the host needs only Docker and KVM.
# The base and the package source are pinned, because the same tools make the same image bytes. Keep SNAPSHOT as in live/pin.env.
FROM debian@sha256:db311a288aef4e4e0a3c2c1de9a948150774c7a16ac449fc117c899faff8902c
ARG SNAPSHOT=20261215T000000Z
RUN rm -f /etc/apt/sources.list.d/* \
  && for a in "debian trixie" "debian trixie-updates" "debian-security trixie-security"; do set -- $a; \
       echo "deb [check-valid-until=no] http://snapshot.debian.org/archive/$1/$SNAPSHOT $2 main"; done >/etc/apt/sources.list \
  && apt-get -o Acquire::Retries=8 update && apt-get -o Acquire::Retries=8 install -y --no-install-recommends --allow-downgrades \
    qemu-system-x86 qemu-utils ovmf cloud-image-utils openssh-client python3 socat curl ca-certificates \
    xorriso mtools squashfs-tools mmdebstrap dosfstools fdisk \
    btrfs-progs cryptsetup-bin lvm2 e2fsprogs xfsprogs zstd imagemagick shellcheck \
    python3-pil gpg debian-archive-keyring ubuntu-keyring \
    grub-common grub-pc-bin \
  && rm -rf /var/lib/apt/lists/*
