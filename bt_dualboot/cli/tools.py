import os
import shlex
import shutil
import subprocess
import sys
from itertools import repeat

from bt_dualboot.win_mount import is_hibernated, locate_windows_mount_points, mount_of


def is_debug():
    return os.environ.get("DEBUG") == "1"


def is_linux():
    return sys.platform.find("linux") == 0


class Halt(SystemExit):
    """The command can't go on: exits with status 1 and the error on stderr

    Properties:
        message (str): the error without the `ERROR: ` prefix and hints
        kind (str): kind of the error, kind of 'environment', 'registry', 'device_not_found'
    """

    def __init__(self, message, kind="environment", text=None):
        """
        Args:
            message (str)
            kind (str)
            text (str): [default: `ERROR: <message>`] full text for stderr
        """
        super().__init__(text if text is not None else f"ERROR: {message}")
        self.message = message
        self.kind = kind


def invariant_and_halt(condition, error_message):
    if condition:
        raise Halt(error_message)


def require_linux():
    invariant_and_halt(not is_linux(), "Intended to be used only from Linux.")


def require_bt_dir_access(linux_key_store):
    """
    Args:
        linux_key_store (LinuxKeyStore)
    """
    invariant_and_halt(
        len(linux_key_store.get_devices_paths()) == 0,
        f"No Bluetooth devices found!\nCheck if your user have access to {linux_key_store.bt_dir} and at least one device paired. Try use sudo.",
    )


def require_bluez_stopped():
    """Check the BlueZ D-Bus name without activating the daemon."""
    try:
        state = subprocess.run(
            [
                "busctl",
                "--system",
                "call",
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "NameHasOwner",
                "s",
                "org.bluez",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as err:
        raise Halt(
            "Couldn't verify that bluetoothd is stopped (requires busctl and the system bus)."
        ) from err

    invariant_and_halt(
        state != "b false",
        "Stop bluetoothd before importing a bond, then start it again after the import.",
    )


def require_chntpw_package():
    invariant_and_halt(
        shutil.which("reged") is None,
        """ Missing dependency `reged`. Install `chntpw` package first.
    See project page: https://pogostick.net/~pnh/ntpasswd/

    Ubuntu/Debian/Mint:
    $ sudo apt install chntpw

    Fedora:
    $ sudo dnf install chntpw

    Arch Linux:
    $ sudo pacman -S chntpw
    """,
    )


def require_univocal_windows_location(user_selected_location):
    """
    Raises:
        SystemExit: when no Windows location found or locations is ambigous
    """

    if user_selected_location is not None:
        return

    win_locations = locate_windows_mount_points()
    how_much = len(win_locations)
    if how_much == 0:
        how_much = "None"

    invariant_and_halt(
        len(win_locations) != 1,
        f"{how_much} Windows locations found, use `--win MOUNT` to point actual Windows location",
    )


FAST_STARTUP_ADVICE = """Turn off Fast Startup in Windows (Control Panel > Power Options >
Choose what the power buttons do), then shut Windows down fully (not restart)."""


def require_writable_windows(windows_path):
    """Halts before any backup or write when the Windows partition must not be written

    Raises:
        SystemExit: when the partition is mounted read-only, or Windows is hibernated on it
    """
    mount = mount_of(windows_path)
    if mount is not None and mount.is_read_only():
        mount_point = shlex.quote(mount.mount_point)
        invariant_and_halt(
            True,
            f"""The Windows partition {mount.mount_point} is mounted read-only.
Nothing changed.

Remount it read-write:
  sudo mount -o remount,rw {mount_point}

If Linux mounted it read-only because Windows Fast Startup or hibernation is on,
don't force it read-write instead:
{FAST_STARTUP_ADVICE}""",
        )

    invariant_and_halt(
        is_hibernated(windows_path),
        f"""Windows is hibernated on {windows_path} (Fast Startup or hibernation).
Windows would resume with its own copy of the registry, so the keys would be lost,
and writing to a hibernated partition can corrupt it.
Nothing changed.

{FAST_STARTUP_ADVICE}""",
    )


def print_header(caption):
    """
    Prints:
        Underlined header
        =================
    """
    print()
    print(caption)
    print("".join(repeat("=", len(caption))))


KIND_LABELS = {"classic": "classic", "le": "LE"}


def device_line(device, qualify_macs=frozenset()):
    """
    Args:
        device (BluetoothDevice)
        qualify_macs (set<str>): MACs listed more than once: add the key kind and the adapter

    Returns:
        str: kind of ' [AA:BB:CC:DD:EE:FF] Headphones (LE, adapter A4:6B:6C:9D:E2:FB)'
    """
    line = f" [{device.mac}] {device.name}"
    if device.mac not in qualify_macs:
        return line

    details = [KIND_LABELS[device.kind]] if device.kind is not None else []
    details.append(f"adapter {device.adapter_mac}")
    return f"{line} ({', '.join(details)})"


def print_devices_list(
    section_id,
    caption,
    devices,
    annotation=None,
    message_not_found=None,
    bot=False,
    qualify_macs=frozenset(),
):
    """Prints devices list with caption and annotation or not found fallaback message

    Args:
        section_id (str): unique string for bot=True, delimeter characteres not allowed
        caption (str)
        devices (list<BluetoothDevice>)
        annotation (str) [optional]
        message_not_found (str) [optional]
        bot (bool): format parsable output for robots, one line per device
            NOTE: unchanged format: a dual-mode device gives two identical lines
        qualify_macs (set<str>): @see `device_line`, ignored for bot=True
    """
    any_device = devices is not None and len(devices) > 0

    if bot is True:
        if any_device:
            for device in devices:
                print(f"{section_id} {device.mac} {device.name}")
        else:
            print(f"{section_id} NONE")
        return

    if any_device or message_not_found is not None:
        print_header(caption)

        if any_device:
            if annotation is not None:
                print()
                print(annotation)
                print()

            for device in devices:
                print(device_line(device, qualify_macs))
            pass
        elif message_not_found is not None:
            print()
            print(message_not_found)
