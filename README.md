Sync Bluetooth for dualboot Linux and Windows
=============================================

User-friendly tool that makes your Bluetooth devices work in both Windows and Linux without the re-pairing chore.
  [more about the dualboot Bluetooth issue](#dualboot-bluetooth-issue)

### bt-dualboot
  * doesn't require rebooting 3 times
  * asks you for as few details as possible
  * works with classic and Bluetooth LE devices
  * ... [see all advantages and alternatives](#advantages-and-alternatives)

[How to install](#install)

**For developers**: check out the [Developer insights](README-dev.md) for useful development and testing tips.

### Usage: shortest way

Assuming you already have paired devices in Windows, boot to Linux and pair them there too.
Syncing is then as simple as the following 2 steps:

**1. Mount the Windows partition**

The application probes and uses the mounted Windows partition automatically. Otherwise use [--win /mnt/win/path/](#--win-mntwinpath).
The partition must be mounted with [write access](#troubleshooting-windows-partition-write-access).

**2. Sync all devices available for sync**

```console
$ sudo bt-dualboot --sync-all

Syncing...
==========
 [C2:9E:1D:E2:3D:A5] Keyboard K380
...done

```

NOTES:
  (i) **sudo** tip: this tool needs read-only access to Bluetooth device configuration files, which are inaccessible to a regular user. If you run it through `uvx` rather than a [distribution package](#distribution-packages), see [the uv notes](#with-uv).
  (ii) [--backup vs --no-backup](#--backup-vs---no-backup): you will be asked about your Windows Registry backup strategy
  (iii) use `--dry-run` to preview the effects of any command

### Usage: choose the device manually

1. List device info

```console
$ sudo bt-dualboot -l

Works both in Linux and Windows
===============================
 [A4:BF:C6:D0:E5:FF] WH-1000XM4

Needs sync
==========

Following devices available for sync with `--sync-all` or `--sync MAC` options.

 [C2:9E:1D:E2:3D:A5] Keyboard K380

Have to be paired in Windows
============================

Following devices unavailable for sync unless you boot Windows and pair them

 [E9:1D:FE:2A:C3:C8] JBL GO

Missing pairing key
===================

Following devices do not have a pairing key and so cannot be synced

 [22:94:90:56:EE:38] Mouse M590

```


2. Sync devices using their MAC

```console
$ sudo bt-dualboot --sync C2:9E:1D:E2:3D:A5

Syncing...
==========
 [C2:9E:1D:E2:3D:A5] Keyboard K380
...done

```

See [`bt-dualboot -h`](#cli-reference), `man bt-dualboot` and the chapters below for details.

## Install

### Distribution packages

Native packages pull in `chntpw` and install the `bt-dualboot` command and its man page.

**Ubuntu and derivatives**: [`ppa:vhrabar/tools`](https://launchpad.net/~vhrabar/+archive/ubuntu/tools):

```console
$ sudo add-apt-repository ppa:vhrabar/tools
$ sudo apt install bt-dualboot-sync
```

**Fedora and rpm-based distributions**: [`copr:vhrabar/bt-dualboot-sync`](https://copr.fedorainfracloud.org/coprs/vhrabar/bt-dualboot-sync/):

```console
$ sudo dnf copr enable vhrabar/bt-dualboot-sync
$ sudo dnf install bt-dualboot-sync
```

**Arch and derivatives**: [`bt-dualboot-sync`](https://aur.archlinux.org/packages/bt-dualboot-sync) in the AUR:

```console
$ yay -S bt-dualboot-sync
```

### With uv

On any other distribution (including Ubuntu 24.04), run it from PyPI with [uv](https://docs.astral.sh/uv/).
This needs Python 3.11+ (uv fetches it on demand) and the `chntpw` package installed separately (see https://pogostick.net/~pnh/ntpasswd/):

```console
$ uvx --from bt-dualboot-sync bt-dualboot --help
```

For a persistent `bt-dualboot` command:

```console
$ uv tool install bt-dualboot-sync
```

NOTES: **sudo** — `--sync*` and `-l` require read-only access to Bluetooth device configuration files, which are inaccessible to a regular user,
so run those under `sudo`. Make sure `uvx` (or the `uv tool` binary) is reachable by root: install uv system-wide, o
r use `sudo env "PATH=$PATH" uvx --from bt-dualboot-sync bt-dualboot ...`.

### Supported OS

Supported:

* Potentially any Linux-based system that keeps its Bluetooth configuration in `/var/lib/bluetooth` in the same format as BlueZ on Ubuntu
* Windows 10+

Tested on: Windows 10/11 and Ubuntu 25.10/26.04/26.10, Fedora 44/45 and Arch Linux.

## Advanced usage

### Import a Windows Classic bond into BlueZ

Use this after pairing a Classic Bluetooth device in Windows when its earlier Classic bond still exists in BlueZ. Match the device and adapter across both systems. The Windows partition can be mounted read-only.

Preview the update while BlueZ is running.

```console
sudo bt-dualboot --win /mnt/windows --pull C2:9E:1D:E2:3D:A5 --dry-run
```

Stop Bluetooth before importing so the daemon loads the updated key from disk when it starts again. On systems using systemd, run:

```console
sudo systemctl stop bluetooth.service
sudo bt-dualboot --win /mnt/windows --pull C2:9E:1D:E2:3D:A5
sudo systemctl start bluetooth.service
```

The command replaces the Classic link key inside that existing BlueZ device record. It backs up the original file under `/var/backup/bt-dualboot` with owner-only access. Use `--backup PATH` to choose another backup directory. To roll back, stop BlueZ, restore the reported backup to the reported info path with mode 0600, and start BlueZ again.

### --backup vs --no-backup

The Windows Registry update is performed in a safe way using `chntpw/reged` without changing the Hive file's size (`reged -N -E`). Nevertheless, `chntpw` is an unofficial tool, so a backup is not a bad idea. The application performs it however you prefer.

You have to choose your backup strategy explicitly.

```console
$ sudo bt-dualboot --sync-all
usage: ....
bt-dualboot: error: Neither backup option given!

    Windows Registry Hive file will be updated!
    chntpw/reged tool is non-official and hackish Hive file editing tool.
    It is recommended to do backup prior writing into Hive file.

    Use:
      -b [path], --backup [path]    [default: /var/backup/bt-dualboot]
      -n, --no-backup               process without backup

    WARNING:
        Windows Registry Hive file may contain sensitive data. You shouldn't keep this file
        on a storage which may be accessed by others. Consider to remove backup files as soon
        as possible after ensure Windows boots and works correctly.
```

Backups are readable by root only. After a backup the application prints the command that restores it.

### --restore

`--restore` puts a backup back in place of the Windows Registry Hive file:

```console
$ sudo bt-dualboot --restore /var/backup/bt-dualboot/SYSTEM-2026-12-12--10-00-00 --win /mnt/win
> BACKUP /mnt/win/Windows/System32/config/SYSTEM to /var/backup/bt-dualboot/SYSTEM-2026-12-12--10-05-00
  To restore: sudo bt-dualboot --restore /var/backup/bt-dualboot/SYSTEM-2026-12-12--10-05-00 --win /mnt/win
> RESTORE /var/backup/bt-dualboot/SYSTEM-2026-12-12--10-00-00 to /mnt/win/Windows/System32/config/SYSTEM
```

- The file must be a registry hive of the same size as the current one. A sync never changes the size, so a different size means it's a backup of another hive, or Windows has changed the hive since. Such a file is refused and nothing changes.
- The current hive is backed up first, to `--backup [path]` or the default directory, so a restore can be undone too. `--no-backup` can't be used.
- Use `--dry-run` to run the checks without changing anything.

### --win /mnt/win/path/

By default the application recognizes and uses the mounted Windows partition. If it isn't found, or more than one Windows partition exists, you have to provide the mount point with the `--win` parameter.

Use `--list-win-mounts` to list the recognized Windows partitions.

```console
$ bt-dualboot --list-win-mounts

Windows locations:
==================
 /media/user/win_foo
 /media/user/win_bar

$ sudo bt-dualboot --win /media/user/win_foo -l
```

#### Troubleshooting: Windows partition write access

If the Windows partition is mounted read-only, you have to remount it read-write:

```console
$ sudo mount -o remount,rw /mnt/win/path
```

If it still mounts read-only, Windows was most likely hibernated or shut down with Fast Startup enabled. Disable Fast Startup in Windows and shut it down fully.

### Machine processing: --json

With `--json` every command prints one JSON document on stdout, for scripts and other programs:

```console
$ sudo bt-dualboot --sync-all --backup --json
{
  "schema": 1,
  "version": "0.2.0",
  "dry_run": false,
  "windows_mount": "/mnt/win",
  "backup": {
    "file": "/var/backup/bt-dualboot/SYSTEM-2026-12-12--10-00-00",
    "target": "/mnt/win/Windows/System32/config/SYSTEM"
  },
  "synced": [
    {
      "mac": "C2:9E:1D:E2:3D:A5",
      "name": "Headphones",
      "adapter_mac": "A4:6B:6C:9D:E2:FB",
      "kind": "classic",
      "class": "0x240404"
    }
  ]
}
```

Schema version 1. These keys are always present:

| Key | Type | Meaning |
|---|---|---|
| `schema` | number | Version of this schema; it changes only when a key changes meaning or is removed |
| `version` | string | Version of bt-dualboot |
| `dry_run` | boolean | `--dry-run` was given: nothing was written |
| `windows_mount` | string or null | The Windows partition the command used; null when it didn't use one |

The other keys appear only for the actions that ran:

| Key | Type | Action |
|---|---|---|
| `list` | object | `-l`: the lists `works`, `needs_sync`, `missing_win` and `missing_pairing_key`, each a list of devices |
| `win_mounts` | list of strings | `--list-win-mounts`: the Windows partitions found |
| `backup` | object | `--backup`, also before `--restore`: `file` is the backup, `target` the hive that was backed up |
| `synced` | list of devices | `--sync`, `--sync-all`: the devices synced (with `--dry-run`, those that would be); empty when there was nothing to sync |
| `imported` | object | `--pull`. Includes `device`, `target`, the `backup` path if one was created, and `changed` for a completed write. |
| `restored` | object | `--restore`: `file` is the backup put back, `target` the hive |
| `error` | object | The command failed: `type` and `message`, see below |

A device is an object:

| Key | Type | Meaning |
|---|---|---|
| `mac` | string | Device MAC address |
| `name` | string or null | Name from Linux |
| `adapter_mac` | string | MAC address of the adapter it is paired with |
| `kind` | string or null | `classic` (LinkKey) or `le` (LongTermKey); null for a device without a pairing key. A dual-mode device appears once per kind |
| `class` | string or null | Bluetooth device class, kind of `0x240404` |

On an error the exit status is 1, and the document holds the results up to the error and an `error` object. Its `type` is one of:

- `environment`: something needed is missing, kind of no Windows partition, no access to `/var/lib/bluetooth`, a read-only or hibernated Windows partition, or no `reged`
- `registry`: the registry couldn't be read or written
- `device_not_found`: a device given to `--sync` doesn't exist or is already synced
- `bluez`: the BlueZ record could not be backed up or updated
- `invalid_backup`: the file given to `--restore` isn't a backup of the hive

Warnings are printed on stderr, so stdout always parses. An invalid command line still prints the usage on stderr and exits with status 2.

`--bot` is the legacy line output of earlier versions, kept unchanged for `-l` and `--sync-all`: one `section MAC name` line per device. It can't be used with `--json`.


## Dualboot Bluetooth issue

Every time a Bluetooth device is paired in one dualboot OS, it stops working in the other. This happens because both OSes use the same Bluetooth adapter with the same MAC. Each pairing process generates new pairing keys for the adapter's MAC, so the previous pairing key saved in the other OS becomes obsolete.

The solution is to sync the saved pairing keys between both OSes. This answer describes how to do it manually: https://unix.stackexchange.com/a/255510/411221

This application implements the approach suggested in this [comment](https://unix.stackexchange.com/questions/255509/bluetooth-pairing-on-dual-boot-of-windows-linux-mint-ubuntu-stop-having-to-p#comment545967_255510), which copies pairing keys directly from Linux to Windows, avoiding multiple reboots. For Bluetooth LE devices the LTK, ERand and EDIV keys are copied as well.


## Advantages and alternatives

**bt-dualboot**:

* doesn't require rebooting multiple times
* [simple install](#install) — native packages for Ubuntu, Fedora and Arch, or straight from PyPI
* provides a single [simple CLI](#cli-reference), doesn't require invoking additional scripts
* discovers the mounted Windows partition automatically
* supports classic (BR/EDR) and Bluetooth LE devices
* safe update of the Windows Registry without changing the file size (rewrite only)
* [backs up the Windows Registry](#--backup-vs---no-backup) before the update
* doesn't require importing/exporting files or handling encoding issues
* allows `--dry-run` before making actual changes


## CLI reference

```console
$ bt-dualboot -h
usage: bt-dualboot [-h] [--version] [-l] [--list-win-mounts] [--json] [--bot]
                   [--dry-run] [--win MOUNT] [--sync MAC [MAC ...]]
                   [--sync-all] [--pull MAC] [-n] [--restore FILE] [-b [path]]

Sync Bluetooth pairing keys between Linux and Windows (v0.2.0)

options:
  -h, --help            show this help message and exit
  --version             print version

List resources:
  -l, --list            [root required] list bluetooth devices
  --list-win-mounts     list mounted Windows locations
  --json                JSON output for scripts (every command)
  --bot                 legacy line output (-l, --sync-all), use --json

Sync keys:
  --dry-run             print actions to do without invocation
  --win MOUNT           Windows mount point (advanced usage)
  --sync MAC [MAC ...]  [root required] sync specified device
  --sync-all            [root required] sync all paired devices
  --pull MAC            [root required] import a Windows Classic link key into
                        BlueZ

Backup and restore:
  -n, --no-backup       process without backup
  --restore FILE        [root required] restore a backup, backing up the
                        current Registry first
  -b [path], --backup [path]
                        path to backup directory, default: /var/backup/bt-
                        dualboot
```

## License

Released under the MIT License. See [`LICENSE`](LICENSE).

Fork of [x2es/bt-dualboot](https://github.com/x2es/bt-dualboot) by Konstantin Ivanov.

Copyright © 2022 Konstantin Ivanov

Copyright © 2026 Vedran Hrabar
