# Everything that the VM tests and the live image build need, so the host needs only Docker and KVM.
FROM debian:13
RUN apt-get update && apt-get install -y --no-install-recommends \
    qemu-system-x86 qemu-utils ovmf cloud-image-utils openssh-client python3 socat curl ca-certificates \
    xorriso mtools squashfs-tools mmdebstrap dosfstools grub-pc-bin grub-efi-amd64-bin grub-common \
    btrfs-progs cryptsetup-bin lvm2 parted e2fsprogs xfsprogs zstd tesseract-ocr imagemagick shellcheck \
    python3-pil gpg debian-archive-keyring ubuntu-keyring \
  && rm -rf /var/lib/apt/lists/*
