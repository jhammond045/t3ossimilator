# The live USB

For a PC that does not start, that you cannot log in to, or that you want to refit before you use it. It starts a small Debian in memory,
finds the installed systems, and refits the one that you name.

It **never** formats, partitions, resizes or repairs a disk. There is no code for that in it.

## Make the stick

You need a drive of 1 GB or more. **Writing the image erases that drive.** So look twice at which one it is:

```sh
sha256sum -c SHA256SUMS --ignore-missing
lsblk -d -o NAME,SIZE,MODEL,TRAN           # find the stick. TRAN is usb
sudo dd if=t3ossimilator-live-0.1.0-amd64.iso of=/dev/sdX bs=4M conv=fsync status=progress
```

On macOS and Windows, balenaEtcher or Rufus (in "DD" mode) write it too. Nobody has tested those with this image.

It starts on 64-bit Intel and AMD PCs, with UEFI or BIOS. Secure Boot can stay on. ARM PCs and Macs with Apple chips do not work.
The image has no firmware for Wi-Fi cards: use a cable or your phone's USB tethering, or build one with `live/build.sh --firmware`.

## Use it

1. Start the PC from the stick. Nobody can log in over the network, and the live system opens no port.
2. An encrypted disk asks for its passphrase. Without it, that disk is skipped.
3. You see each installed system: name, host name, users, disk, and when it was last used.
4. Choose its number, and **type its host name**. Anything else goes back.
   On Arch and Omarchy, update the system first if it was off for some weeks: choose "a shell in the system", and run `pacman -Syu`.
   The servers keep only the newest packages, and this program never does a partial upgrade.
5. Choose "refit", "only show", "undo an earlier refit" or "a shell in the system".
6. The questions are the same as on a running PC: modules, each risk, slimming, then the full list of changes, then a yes.
7. Remove the stick and start the PC. A service finishes what needs the running system, such as T3 Code and the tools in the home folder.
   It makes only what you approved on the stick, and then turns itself off. `sudo t3ossimilator verify` shows the result, `journalctl -u t3ossimilator-resume` the work.

Until you chose a system, disks are mounted read-only, without even replaying a journal.

It refuses a system that is hibernated, whose file system has errors, whose `fstab` names a disk that is not there, or that it does not
support. It changes no start entries: the EFI variables of the PC are not visible to the refitted system.

## Without a person

```sh
t3ossimilator live --list --json
t3ossimilator live --unlock-with passphrase-file --list --json
t3ossimilator live --system ID --confirm HOSTNAME --do apply --yes -- --preset standard --approve always-on
```

`--do` is `plan`, `apply`, `rollback` or `status`. The options after `--` are those of that command. A serial console works too (115200).

## Build it

```sh
live/build.sh                    # needs Docker. About 5 minutes, and 3 GB of free disk
live/build.sh --firmware         # with firmware that is not free software
```

Everything comes from one moment of the Debian archive, which `live/pin.env` names, and is signed by Debian. Two builds give the same bytes.
Debian's security fixes arrive when `pin.env` gets a newer moment, so build a new image for each release.
Before you give an image to others, read [the license notes](../THIRD_PARTY.md#the-live-usb-image).
