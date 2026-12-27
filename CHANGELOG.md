# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Import a Windows Classic link key into an existing BlueZ bond with an optional dry run and a private backup before every write.

## [0.2.0] - 2026-12-13

### Security

- Registry backups are readable by root only: the backup is created with mode `0600` in a directory with mode `0700`. A backup is a full copy of the `SYSTEM` hive, which holds secrets, but it used to take the hive's own mode (often `0777` on NTFS mounts) or the default umask. The default directory `/var/backup/bt-dualboot`, and backups that earlier versions left in it, are made private. A directory given with `--backup` is never changed; the tool warns when other users can access it.

### Added

- `--restore FILE` puts a registry backup back. The file must be a registry hive of the same size as the current one, since a sync never changes the hive's size; otherwise it is refused and nothing changes. The current hive is backed up first, to `--backup [path]` or the default directory, so a restore can be undone too. The hive is replaced in one step, so an interruption never leaves it half-written. `--dry-run` runs the checks only. The hint printed after a backup now gives the `--restore` command instead of `cp`.
- `--json` prints the result of any command as one JSON document on stdout, for scripts: the device lists, the backup, the synced devices, the restored file, and on failure an error with exit status 1. Devices carry their adapter and key kind. Warnings stay on stderr, so the output always parses. The schema is documented in the README.
- `--sync`, `--sync-all` and `--restore` refuse to write to a Windows partition that is mounted read-only, and say how to remount it, or on which Windows is hibernated or was shut down with Fast Startup, where Windows would resume with its own copy of the registry and drop the keys. The check runs before the backup, so a failed sync leaves no backup behind. `-l` and `--dry-run` still work on such a partition.

### Changed

- Devices are matched by Bluetooth adapter, device MAC and key kind (classic or LE) instead of by MAC alone. A dual-mode device, which has both a classic and an LE key, is listed and synced once per key kind, and `-l` adds the key kind and adapter for a device listed more than once. `--sync MAC` syncs every adapter and key kind of that device that needs it.
- `--bot` is kept unchanged for existing scripts but is now legacy: use `--json`. It can't be combined with `--json`.
- Python 3.15 is listed as supported.

### Fixed

- Pairing keys are read from and written to the ControlSet Windows boots from, as named by `Select\Current`. After a "Last Known Good Configuration" recovery that is `ControlSet002`, and keys written to `ControlSet001` were ignored by Windows.
- A device paired with two Linux adapters is no longer taken for a Linux and Windows pair: `--sync-all` wrote one adapter's key into Windows under the other.
- Dual-mode devices sync both keys. Paired in Windows as both classic and LE, such a device was missing from every list behind a misleading warning; paired as classic only, it showed as synced while its LE key differed, and only the classic key was ever written.
- Only BlueZ's own `ADAPTER/DEVICE/info` files are read, so a copy of an `info` file elsewhere in `/var/lib/bluetooth`, such as a backup one folder too deep, no longer crashes the tool. A device whose `info` can't be read or parsed is skipped with a warning, and the other devices still list and sync. An unreadable file used to show silently as a device without keys.

## [0.1.5] - 2026-11-27

### Fixed

- The release is published to PyPI again; 0.1.4 never reached it. Its build failed because the source distribution included the test data, whose folder names contain `:` (they are named after Bluetooth MAC addresses), and current `uv` refuses to build from such an archive. The source distribution now holds only the package, the man page, the changelog and the README.

## [0.1.4] - 2026-11-27

### Changed

- Devices are listed in a stable order (sorted by adapter and device MAC) by `-l` and `--sync-all`, instead of the order the filesystem happens to return them in.
- `--list-win-mounts` lists every Windows partition it finds and exits successfully when there are none or several, which is when it is most useful. It prints "No Windows partitions found" instead of an empty list. `-l`, `--sync`, `--sync-all` and `--backup` still need exactly one Windows partition, or `--win`.
- Registry errors are reported as a short message instead of a Python traceback: what failed, that nothing was changed, and the usual causes (a read-only mount, or Windows Fast Startup or hibernation). The exit status is 1. `DEBUG=1` still shows the traceback.
- `--sync` rejects a MAC address that is not in the full `XX:XX:XX:XX:XX:XX` form, with a message saying so.
- The hint for a missing `reged` also gives the `dnf` and `pacman` commands for installing `chntpw`.
- The Ubuntu packages are published for 26.04 and 26.10. 25.10 has reached its end of life, and Launchpad no longer accepts uploads for it.

### Fixed

- `--sync-all` writes every device. Classic devices paired with the same Bluetooth adapter share one registry key, and each one overwrote the previous, so only the last device per adapter was saved, while the output still said `done`.
- BLE devices paired with LE Secure Connections now count as synced once pushed. BlueZ stores `EDiv=0` and `Rand=0` for them, which were read as missing, so these devices stayed under "Needs sync" and were rewritten on every run.
- BLE devices with a long-term key that are not paired in Windows are listed under "Have to be paired in Windows" instead of "Missing pairing key".
- A device name containing `%` (such as `JBL 100% Bass`) no longer crashes the tool, and neither does a device without a `Name`: it is shown by its alias, or by its MAC address when it has no alias either.
- Windows partitions mounted at a path with a space, such as the common `/media/user/Windows Drive`, or with characters like `[ ]`, are found by auto-discovery and `--list-win-mounts`.
- A write to a read-only Windows partition is reported as an error. `reged` reports success in that case while saving nothing, so the tool claimed devices were synced when they were not.
- `--sync --dry-run` no longer prints `synced … successfully`.
- The Ubuntu packages reach the PPA. Launchpad rejected every 0.1.x upload because only the first series' upload carried the source tarball, and that series was no longer accepting uploads.
- The man page shows the release version. Packages built from the release tarball (Ubuntu and Arch) showed 0.1.0.

## [0.1.3] - 2026-09-12

### Fixed

- The Ubuntu packages build again. Releases cut on the same day were given changelog timestamps in the wrong order, because the offset that separates them was written as `+N minutes`, which GNU date on Ubuntu 24.04 reads as a timezone rather than a relative time. The timestamps are now computed from the epoch, which every supported version reads the same way.

## [0.1.2] - 2026-09-12

### Fixed

- The Ubuntu packages build again: the `Programming Language :: Python :: 3.15` classifier was rejected by 25.10, whose `trove-classifiers` predates that version, so it is dropped until 3.15 is released.
- Successive releases cut on the same day no longer share a timestamp in the generated `debian/changelog`, which dpkg requires to be strictly ordered.

## [0.1.1] - 2026-09-12

### Added

- Distribution packages, built from the release tarball so every channel ships the same code as PyPI:
  - Ubuntu, from [`ppa:vhrabar/tools`](https://launchpad.net/~vhrabar/+archive/ubuntu/tools) for 25.10, 26.04 and 26.10.
  - Fedora, from [`copr:vhrabar/bt-dualboot-sync`](https://copr.fedorainfracloud.org/coprs/vhrabar/bt-dualboot-sync/) for 43, 44, 45 and rawhide.
  - Arch, as [`bt-dualboot-sync`](https://aur.archlinux.org/packages/bt-dualboot-sync) in the AUR. It provides and conflicts with `bt-dualboot` and `bt-dualboot-ng`, which install the same command.
- A `bt-dualboot(1)` man page, shipped by all three distribution packages.

## [0.1.0] - 2026-09-12

### Added

- The first release of this fork of [x2es/bt-dualboot](https://github.com/x2es/bt-dualboot): it carries the community fixes that were merged upstream but never published, and modernises packaging, tooling and CI around `uv` package manager.
- Published to PyPI as `bt-dualboot-sync` (the command is still `bt-dualboot`).
- Bluetooth 5.1 / LE device support: LTK, ERand and EDIV keys are read from the Linux `info` file and written to `ControlSet001\Services\BTHPORT\Parameters\Keys` in the Windows registry. Contributed by [@Simon128](https://github.com/Simon128); never released upstream.
- `--list` reports a *Missing pairing key* group for devices that have no key to sync, instead of leaving them unexplained. Contributed by [@asarium](https://github.com/asarium) in [#1](https://github.com/vhrabar/bt-dualboot/pull/1); never released upstream.
- `dev/start-windows-vm`, which boots the installed Windows partition in a QEMU VM with the Bluetooth adapter passed through, so a sync can be verified without rebooting. Autodetects the Windows disk and the Bluetooth USB device, with manual overrides.

### Changed

- Requires Python 3.11 or newer; tested against 3.11, 3.12 and 3.13.
- Packaging moved from Poetry to `uv` with the `hatchling` build backend; `uv.lock` replaces `poetry.lock`.
- Docker images and the `dev/` scripts install and run the project through `uv`.

### Fixed

- No longer crashes on devices without a `LinkKey` in the Windows registry. Contributed by [@asarium](https://github.com/asarium) in [#1](https://github.com/vhrabar/bt-dualboot/pull/1); never released upstream.
- `[General]/Class=` in `/var/lib/bluetooth/ADAPTER_MAC/DEVICE_MAC/info` is treated as optional, instead of failing when it is absent. Fixed upstream by [@x2es](https://github.com/x2es) in [x2es/bt-dualboot#4](https://github.com/x2es/bt-dualboot/pull/4); never released.
- The "paired for multiple BT-adapters" warnings print the device MACs again; they were literal text because of a missing f-string prefix. Fixed upstream by [@J3RN](https://github.com/J3RN) in [x2es/bt-dualboot#9](https://github.com/x2es/bt-dualboot/pull/9); never released.
- `raise ... from err` on the device-not-found path, so the underlying error is no longer reported as an unexpected exception during handling.

[Unreleased]: https://github.com/vhrabar/bt-dualboot/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.5...v0.2.0
[0.1.5]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.4...v0.1.5
[0.1.4]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/vhrabar/bt-dualboot/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/vhrabar/bt-dualboot/releases/tag/v0.1.0
