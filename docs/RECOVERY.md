# Recovery

Each run has a folder `/var/lib/t3ossimilator/runs/<time>/`, which only root can read:

| File | |
|---|---|
| `plan.json` | what was approved |
| `journal.jsonl` | each change, written before it happens |
| `files/` | the old content of each file that changed |
| `packages.txt` | all packages and versions from before the run |
| `logs/` | everything that the installers said |
| `recover.sh` | puts the old files back, with nothing but `sh` |

Keep a real backup too. These folders are on the same disk, and they have only what the program changed.

## The PC works, and I want the old state back

```sh
sudo t3ossimilator rollback            # the last run
sudo t3ossimilator rollback RUN        # one run, from `t3ossimilator status`
sudo t3ossimilator rollback --only screens,t3code
sudo t3ossimilator rollback --all
```

It goes backwards through the journal: files, packages, services, groups, and the lines that installers added to your `.bashrc` and similar files. It leaves a file that you changed after the run, and says
where its old version is. `--force` takes the old version anyway. Packages that something else needs by now stay.

What it does not undo, and says so:
- Dev tools in the home folder (`~/.local/bin`, `~/.bun`, `~/.vite-plus`, `~/.cache/ms-playwright`) and the work and logins in `~/.claude`, `~/.codex`, `~/.t3`. Delete them yourself if you do not want them
- Programs that still run with the old settings, until a restart

With snapper, as on Omarchy, there is also a snapshot from before each run. `snapper list` shows it.

## I cannot log in over SSH any more

Wait 5 minutes: unconfirmed changes of SSH and the firewall go back by themselves. This timer does not survive a restart, so
after one, or after you confirmed by mistake, use the keyboard of the PC:

```sh
sudo t3ossimilator rollback --only ssh-keys-only,firewall
```

## The run was cut off

After a power cut, `t3ossimilator status` says `STOPPED IN THE MIDDLE`. Each file is the old or the new one, never half of one.
Run `apply` again to go on, or roll it back. If packages were being installed, first run `sudo dpkg --configure -a` (Debian, Ubuntu),
or remove `/var/lib/pacman/db.lck` if no pacman runs (Arch).

## The PC does not start

Start a live USB. With the [one of t3ossimilator](LIVE-USB.md), choose the system and then "undo an earlier refit".

With any other, mount the system and use the script of the run. It needs no Python:

```sh
mount /dev/YOUR-ROOT /mnt          # with Btrfs: -o subvol=@
ls /mnt/var/lib/t3ossimilator/runs
sh /mnt/var/lib/t3ossimilator/runs/RUN/recover.sh /mnt
```

It puts files back. It does not change packages: compare `packages.txt` with the installed ones after the PC starts again.
Kernel settings are in `/etc/sysctl.d/90-t3os*.conf`, `/etc/modprobe.d/90-t3os*.conf` and `/etc/systemd/system.conf.d/9*-t3os*.conf`, all removed by that script.
This program never changes the kernel, the boot loader, the initramfs settings, `fstab` or partitions.
