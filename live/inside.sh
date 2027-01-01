#!/usr/bin/env bash
# The part of build.sh that runs in the container.
set -euo pipefail
source /live/pin.env
export SOURCE_DATE_EPOCH LC_ALL=C TZ=UTC
mirror=https://snapshot.debian.org/archive/debian/$SNAPSHOT
security=https://snapshot.debian.org/archive/debian-security/$SNAPSHOT
list() { sed 's/#.*//' "$1" | xargs | tr ' ' ,; }
packages=$(list /live/packages.txt) components=main
[[ -z $FIRMWARE ]] || { packages+=,$(list /live/firmware.txt); components="main non-free-firmware"; }
cd /build
sources="deb $mirror trixie $components
deb $mirror trixie-updates $components
deb $security trixie-security $components"
# No /sys in the new system: it would show the builder the hardware and the EFI variables of the PC that runs it.
# /debs keeps downloaded packages for the next build. apt checks each one against the signed lists.
bootstrap() { # <variant> <packages> <target> <more options>
  local variant=$1 want=$2 target=$3; shift 3
  printf '%s\n' "$sources" | mmdebstrap --mode=root --variant="$variant" --include="$want" \
    --aptopt='Acquire::Check-Valid-Until "false"' --aptopt='Acquire::Retries "8"' --skip=download/empty --skip=essential/unlink --skip=cleanup/apt/cache --skip=chroot/mount/sys \
    --setup-hook='mkdir -p "$1/var/cache/apt/archives/partial"; cp -n /debs/*.deb "$1/var/cache/apt/archives/" 2>/dev/null || true' \
    --customize-hook='cp -n "$1"/var/cache/apt/archives/*.deb /debs/ 2>/dev/null || true' "$@" trixie "$target" -
}
# Boot loaders come from the same snapshot, not from the container.
bootstrap extract shim-signed,grub-efi-amd64-signed,grub-efi-amd64-bin,grub-pc-bin,grub-common boot
bootstrap minbase "$packages" root --customize-hook='bash /live/customize.sh "$1"'

if grep -q ' /build/root/' /proc/mounts; then echo "build: something is still mounted in the new system" >&2; exit 1; fi

mkdir -p iso/live iso/boot/grub/i386-pc iso/EFI/BOOT iso/licenses iso/.disk
echo "t3ossimilator $VERSION live USB" >iso/.disk/info # the signed GRUB looks for this file
cp root/boot/vmlinuz-* iso/live/vmlinuz; cp root/boot/initrd.img-* iso/live/initrd
format='${Package}\t${Version}\t${source:Package}\t${source:Version}\n'
chroot root dpkg-query -W -f "$format" | sort >iso/licenses/packages.tsv
for deb in /build/boot/var/cache/apt/archives/*.deb; do
  case $deb in */shim-* | */grub-*) dpkg-deb --showformat="$format" -W "$deb" ;; esac
done | sort >iso/licenses/boot-loaders.tsv
sed "s/@SNAPSHOT@/$SNAPSHOT/g; s/@VERSION@/$VERSION/g" /live/licenses.txt >iso/licenses/README.txt
mksquashfs root iso/live/filesystem.squashfs -comp zstd -Xcompression-level 19 -noappend -no-progress -quiet -no-exports -wildcards -e 'boot/*' 'initrd.img*' 'vmlinuz*'

# UEFI: the signed loaders of Debian, so Secure Boot can stay on.
sed "s/@VERSION@/$VERSION/g" /live/grub.cfg >iso/boot/grub/grub.cfg
cp boot/usr/lib/shim/shimx64.efi.signed iso/EFI/BOOT/BOOTX64.EFI
cp boot/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed iso/EFI/BOOT/grubx64.efi
cp boot/usr/lib/shim/mmx64.efi.signed iso/EFI/BOOT/mmx64.efi
touch -d "@$SOURCE_DATE_EPOCH" iso/EFI/BOOT/* iso/EFI/BOOT iso/EFI
truncate -s 8M efi.img
mkfs.vfat -n T3REFIT -i 7305A551 --invariant efi.img >/dev/null
mmd -i efi.img ::/EFI ::/EFI/BOOT
mcopy -mi efi.img iso/EFI/BOOT/* ::/EFI/BOOT/
# BIOS
grub-mkimage -d boot/usr/lib/grub/i386-pc -O i386-pc-eltorito -p /boot/grub -o iso/boot/grub/bios.img \
  biosdisk iso9660 part_gpt part_msdos normal linux search search_label configfile echo test serial terminal all_video gfxterm font sleep reboot halt
cp boot/usr/lib/grub/i386-pc/*.{mod,lst} iso/boot/grub/i386-pc/
find iso -exec touch -hd "@$SOURCE_DATE_EPOCH" {} +
date=$(date -ud "@$SOURCE_DATE_EPOCH" +%Y%m%d%H%M%S00)
xorriso -as mkisofs -quiet -o "$NAME" -V T3OSSIMILATOR -J -joliet-long -R --modification-date="$date" --set_all_file_dates "$date" \
  --grub2-mbr boot/usr/lib/grub/i386-pc/boot_hybrid.img --protective-msdos-label -partition_cyl_align off -partition_offset 16 --mbr-force-bootable \
  -append_partition 2 28732ac11ff8d211ba4b00a0c93ec93b efi.img -appended_part_as_gpt -iso_mbr_part_type a2a0d0ebe5b9334487c068b6b72699c7 \
  -b boot/grub/bios.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
  -eltorito-alt-boot -e '--interval:appended_partition_2:::' -no-emul-boot iso
sha256sum "$NAME"
chown "$OWNER" "$NAME"
mv "$NAME" /out/
