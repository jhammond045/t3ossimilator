#!/usr/bin/env bash
# Makes a Debian folder the live system. Runs in the container, with that folder as $1.
set -euo pipefail
r=${1:?the folder}
[[ $r == /build/* && -d $r/etc ]] || { echo "customize.sh: $r is not a build folder" >&2; exit 1; }
install -m 755 /t3ossimilator "$r/usr/local/bin/t3ossimilator"
echo t3ossimilator >"$r/etc/hostname"
printf '127.0.0.1 localhost\n127.0.1.1 t3ossimilator\n::1 localhost\n' >"$r/etc/hosts"
# Nobody can log in over the network: there is no SSH server. The consoles of the PC give a root shell.
mkdir -p "$r/etc/systemd/system/getty@.service.d" "$r/etc/systemd/system/serial-getty@.service.d"
printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin root --noclear %%I $TERM\n' >"$r/etc/systemd/system/getty@.service.d/live.conf"
printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin root --keep-baud 115200,57600,38400,9600 %%I vt100\n' >"$r/etc/systemd/system/serial-getty@.service.d/live.conf"
cat >"$r/root/.bash_profile" <<'P'
# The wizard starts by itself. `q` or Ctrl+C gives a shell.
case $(tty) in
/dev/tty1 | /dev/ttyS0)
  [[ $(tty) != /dev/ttyS0 ]] || stty rows 40 cols 110 2>/dev/null
  t3ossimilator live
  echo; echo 'This is a shell of the live USB. `t3ossimilator live` starts again. `poweroff` or `reboot` ends it.' ;;
esac
P
chroot "$r" systemctl enable NetworkManager.service systemd-timesyncd.service >/dev/null 2>&1
ln -sf /run/NetworkManager/resolv.conf "$r/etc/resolv.conf"
# The live system must not use, resume from, check, or start anything on the disks of the PC.
chroot "$r" systemctl mask hibernate.target suspend.target sleep.target systemd-hibernate-resume.service swap.target apt-daily.timer apt-daily-upgrade.timer \
  e2scrub_all.timer fstrim.timer mdcheck_start.timer mdcheck_continue.timer mdmonitor-oneshot.timer >/dev/null 2>&1
echo 'RESUME=none' >"$r/etc/initramfs-tools/conf.d/resume"
echo 'AUTO -all' >>"$r/etc/mdadm/mdadm.conf"
chroot "$r" update-initramfs -u -k all >/dev/null
# What a live system does not need, and what makes two builds different
rm -rf "${r:?}"/var/cache/apt/* "${r:?}"/var/lib/apt/lists/* "${r:?}"/var/log/* "${r:?}"/var/cache/ldconfig/aux-cache "${r:?}"/var/cache/man \
  "${r:?}"/var/lib/systemd/random-seed "${r:?}"/var/lib/systemd/catalog/database "${r:?}"/usr/share/{man,info,locale}/* "${r:?}"/var/lib/dbus/machine-id \
  "${r:?}"/var/cache/fontconfig "${r:?}"/var/lib/initramfs-tools "${r:?}"/var/cache/debconf/*-old "${r:?}"/var/lib/dpkg/*-old "${r:?}"/etc/.pwd.lock
find "$r/usr/share/doc" -type f ! -name copyright -delete
find "$r/usr" -name __pycache__ -type d -prune -exec rm -rf {} +
: >"$r/etc/machine-id"
