# Recovery

## SSH stopped working

1. Keep any working session open. **Do not restart.** The rollback timer does not survive a restart.
2. If you can open a new SSH connection and want to keep the changes, run `sudo t3ossimilator confirm` in that new session. This stops the timer. It does not test the connection.
3. If you cannot connect, wait five minutes from the first guarded step, then try again. The timer requests rollback of SSH and firewall changes for that run only. A custom `--guard` changes the delay. Zero disables it.
4. If the timer failed, you restarted or you already confirmed, use a local console. Find the run that changed access.

```sh
sudo t3ossimilator status
sudo t3ossimilator rollback --only ssh-keys-only,firewall
```

The second command targets the latest run with outstanding changes. For an earlier run, substitute its ID for `RUN` in `sudo t3ossimilator rollback RUN --only ssh-keys-only,firewall`. Test a fresh connection before closing the console.

## The PC does not start

Boot **any Linux live USB**. Open a root shell. Unlock encrypted storage first. Identify the installed root partition and replace `YOUR-ROOT` below. For a Btrfs root subvolume named `@`, use `mount -o subvol=@ /dev/YOUR-ROOT /mnt` instead.

```sh
mount /dev/YOUR-ROOT /mnt
```

Mount separate filesystems such as `/var`, `/usr` and `/home` under the corresponding directories in `/mnt`. Check that you see the installed system and its run history.

```sh
ls /mnt/var/lib/t3ossimilator/runs
```

Choose the affected run. Replace `RUN` with its directory name. Read the script first. It restores saved files and links and deletes paths recorded as new, **even if you edited them later**. Copy any later work you need elsewhere first.

```sh
cat /mnt/var/lib/t3ossimilator/runs/RUN/recover.sh
sh /mnt/var/lib/t3ossimilator/runs/RUN/recover.sh /mnt
```

Keep the final `/mnt` argument. Without it the script targets the running system. It uses `sh` and standard utilities, without Python. If restoring several runs, start with the newest.

The script covers recorded settings such as `/etc/sysctl.d/90-t3os*.conf`, `/etc/modprobe.d/90-t3os*.conf` and `/etc/systemd/system.conf.d/9*-t3os*.conf`. It does not change packages. After boot, compare installed versions with `packages.txt`. The installer leaves the kernel image, boot loader, initramfs settings, `fstab` and partitions alone.

## A run stopped halfway

Run `sudo t3ossimilator status`. An interrupted run can show `STOPPED IN THE MIDDLE`. The program replaces managed files atomically. Package transactions and third-party installers can still stop halfway.

- On Debian or Ubuntu, finish interrupted package configuration with `sudo dpkg --configure -a`.
- On Arch or Omarchy, remove a stale `/var/lib/pacman/db.lck` only after checking that no package manager is running.

Fix the reported problem, then repeat the original `apply` command or roll back the run.

## Undo a run on a working PC

Run `sudo t3ossimilator status` and choose **one** of these commands. Replace `RUN` with the ID shown by status.

```sh
sudo t3ossimilator rollback                        # latest outstanding run
sudo t3ossimilator rollback RUN                    # specific run
sudo t3ossimilator rollback --only screens,t3code  # selected modules in the latest run
sudo t3ossimilator rollback --all                  # all runs, newest first
```

Review the list before confirming. Rollback works backward through recorded files, packages, services, group changes and installer edits to startup files such as `~/.bashrc`. It can remove a managed block while keeping surrounding edits.

- Later edits and deletions normally stay. Look for the saved copy in the output. To overwrite later changes, add `--force` **on the initial rollback**. Skipped changes can already count as undone afterward.
- Packages needed elsewhere can stay. Removed packages can only be reinstalled if still available. Versions may differ.
- Home-folder tools and logins stay. Check `~/.local/bin`, `~/.bun`, `~/.vite-plus`, `~/.cache/ms-playwright`, `~/.claude`, `~/.codex` and `~/.t3`. Save your work and sign out before manually removing anything. These directories can contain unrelated files.
- Running programs may retain old settings until restart. Check access first.

## Find backups and logs

Each run has a root-only directory at `/var/lib/t3ossimilator/runs/<time>/`. Keep a separate backup. These records live on the same disk and cover only tracked changes.

| Entry | Contents |
|---|---|
| `plan.json` | Plan, approvals and machine details |
| `journal.jsonl` | Records written before and after individual changes |
| `files/` | Saved file contents |
| `packages.txt` | Installed packages and versions before the run |
| `logs/` | Captured installer output, when available |
| `recover.sh` | Offline file recovery script |

With Snapper and a root configuration, as on some Omarchy systems, the program attempts a snapshot before changes unless you use `--no-snapshot`. Check `snapper list` before relying on it.
