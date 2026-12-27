"""Rendering of command results: the CLI collects results, a reporter prints them"""

import json

from bt_dualboot.__meta__ import __version__

from .tools import print_devices_list, print_header

# sections of `-l`, in output order
# fmt: off
LIST_SECTIONS = [
    {
        "id":                "works",
        "caption":           "Works both in Linux and Windows",
    },
    {
        "id":                "needs_sync",
        "caption":           "Needs sync",
        "annotation":        "Following devices available for sync with `--sync-all` or `--sync MAC` options.",
        "message_not_found": "No device found ready to sync.\nTry pair devices first.",
    },
    {
        "id":                "missing_win",
        "caption":           "Have to be paired in Windows",
        "annotation":        "Following devices unavailable for sync unless you boot Windows and pair them",
    },
    {
        "id":                "missing_pairing_key",
        # NOTE: `--bot` keeps the misspelled section id of earlier versions
        "bot_id":            "missing_paring_key",
        "caption":           "Missing pairing key",
        "annotation":        "Following devices do not have a pairing key and so cannot be synced",
    },
]
# fmt: on


class TextReporter:
    """Prints results as they come, for people; `bot=True` lists devices one per line"""

    def __init__(self, bot=False):
        self.bot = bot

    def windows_mount(self, mount_point):
        """The Windows location the command works on"""

    def win_mounts(self, mount_points):
        print_header("Windows locations:")

        if len(mount_points) == 0:
            print(" No Windows partitions found")

        for mount_point in mount_points:
            print(" " + mount_point)

    def devices_list(self, groups, qualify_macs):
        """
        Args:
            groups (dict): section id of LIST_SECTIONS => list<BluetoothDevice>
            qualify_macs (set<str>): MACs listed more than once
        """
        for section in LIST_SECTIONS:
            print_devices_list(
                section.get("bot_id", section["id"]),
                section["caption"],
                devices=groups[section["id"]],
                annotation=section.get("annotation"),
                message_not_found=section.get("message_not_found"),
                bot=self.bot,
                qualify_macs=qualify_macs,
            )

    def backup(self, backup_file, target_file, dry_run, restore_command):
        heading = ["BACKUP"]
        if dry_run:
            heading.insert(0, "DRY RUN")

        print(f"> {' '.join(heading)} {target_file} to {backup_file}")

        if not dry_run:
            print(f"  To restore: {restore_command}")

    def syncing(self, devices, qualify_macs):
        """`--sync-all` is about to push given devices"""
        print_devices_list(
            "syncing", "Syncing...", devices=devices, bot=self.bot, qualify_macs=qualify_macs
        )

    def pushed(self, devices, dry_run):
        """
        Args:
            devices (list<BluetoothDevice>): one per pushed sync unit
            dry_run (bool)
        """
        if dry_run:
            macs = dict.fromkeys(device.mac for device in devices)
            print(f"> DRY RUN: push devices {', '.join(macs)}")

    def sync_done(self, macs, dry_run):
        """`--sync MAC` finished

        Args:
            macs (list<str>): as given on the command line
        """
        if not dry_run:
            print(f"synced {', '.join(macs)} successfully")

    def sync_all_done(self, dry_run):
        print("...done")

    def nothing_to_sync(self):
        print("Nothing to sync")

    def imported(self, device, target, backup, changed, dry_run):
        if not changed:
            print(f"The Classic link key for {device.mac} already matches.")
        elif dry_run:
            print(f"> DRY RUN: import the Windows Classic link key for {device.mac} into {target}")
        else:
            print(f"Imported the Windows Classic link key for {device.mac} into {target}.")
            print(f"Previous BlueZ record: {backup}")

    def restored(self, backup_file, target_file, dry_run):
        heading = ["RESTORE"]
        if dry_run:
            heading.insert(0, "DRY RUN")

        print(f"> {' '.join(heading)} {backup_file} to {target_file}")

    def halt(self, halt):
        """The command stopped with an error

        Args:
            halt (Halt)
        """
        raise halt

    def finish(self):
        """The command completed"""


JSON_SCHEMA_VERSION = 1


def device_dict(device):
    """
    Args:
        device (BluetoothDevice)

    Returns:
        dict: @see the JSON schema in README.md
    """
    # fmt: off
    return {
        "mac":          device.mac,
        "name":         device.name,
        "adapter_mac":  device.adapter_mac,
        "kind":         device.kind,
        "class":        device.klass,
    }
    # fmt: on


class JsonReporter:
    """Collects results and prints one JSON document when the command ends, also on an error

    Warnings stay on stderr, so stdout always parses. @see the JSON schema in README.md
    """

    def __init__(self, dry_run):
        # fmt: off
        self.document = {
            "schema":        JSON_SCHEMA_VERSION,
            "version":       __version__,
            "dry_run":       dry_run,
            "windows_mount": None,
        }
        # fmt: on

    def windows_mount(self, mount_point):
        self.document["windows_mount"] = mount_point

    def win_mounts(self, mount_points):
        self.document["win_mounts"] = list(mount_points)

    def devices_list(self, groups, qualify_macs):
        self.document["list"] = {
            section["id"]: [device_dict(device) for device in groups[section["id"]]]
            for section in LIST_SECTIONS
        }

    def backup(self, backup_file, target_file, dry_run, restore_command):
        self.document["backup"] = {"file": backup_file, "target": target_file}

    def syncing(self, devices, qualify_macs):
        pass

    def pushed(self, devices, dry_run):
        self.document["synced"] = [device_dict(device) for device in devices]

    def sync_done(self, macs, dry_run):
        pass

    def sync_all_done(self, dry_run):
        pass

    def nothing_to_sync(self):
        self.document["synced"] = []

    def imported(self, device, target, backup, changed, dry_run):
        self.document["imported"] = {
            "device": device_dict(device),
            "target": str(target),
            "backup": str(backup) if backup is not None else None,
            "changed": changed and not dry_run,
        }

    def restored(self, backup_file, target_file, dry_run):
        self.document["restored"] = {"file": backup_file, "target": target_file}

    def halt(self, halt):
        """Prints the results so far with the error, exits with status 1"""
        self.document["error"] = {"type": halt.kind, "message": halt.message.strip()}
        self.finish()
        raise SystemExit(1) from halt

    def finish(self):
        print(json.dumps(self.document, indent=2))
