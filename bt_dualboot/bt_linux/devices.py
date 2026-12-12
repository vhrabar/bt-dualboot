import glob
import os
import re
from configparser import Error as ConfigParserError

from .bluetooth_device_factory import bluetooth_devices_factory

# BlueZ names adapter and device directories by MAC, kind of 'A4:6B:6C:9D:E2:FB'
MAC_DIR_RE = re.compile(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}")


def get_adapters_macs(bt_dir):
    """Lists available bluetooths adapeters

    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Returns:
        list<str>: kind of ['A4:6B:6C:9D:E2:FB', ...]
    """
    return sorted(os.listdir(bt_dir))


def get_adapters_paths(bt_dir):
    """Lists paths to available bluetooths adapters

    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Returns:
        list<str>: kind of ['/var/lib/bluetooths/A4:6B:6C:9D:E2:FB', ...]
    """
    return [os.path.join(bt_dir, dir_name) for dir_name in sorted(os.listdir(bt_dir))]


def get_devices_paths(bt_dir):
    """Lists paths to available bluetooths devices

    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Only `<adapter MAC>/<device MAC>/info` is a device: other files BlueZ keeps there
    (`settings`, `cache/`) and stray copies are not.

    Returns:
        list<str>: kind of ['/var/lib/bluetooths/A4:6B:6C:9D:E2:FB/B4:6B:6C:9D:E2:FB/info', ...]
    """
    paths = []
    for path in glob.glob(os.path.join(glob.escape(bt_dir), "*", "*", "info")):
        device_dir = os.path.dirname(path)
        adapter_dir = os.path.dirname(device_dir)
        if MAC_DIR_RE.fullmatch(os.path.basename(adapter_dir)) and MAC_DIR_RE.fullmatch(
            os.path.basename(device_dir)
        ):
            paths.append(path)
    return sorted(paths)


def read_devices(bt_dir):
    """Reads every device, skipping those whose `info` can't be read or parsed

    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Returns:
        (list<BluetoothDevice>, list<(str, str)>): devices, one per key kind (a dual-mode
            device gives two), and (path, reason) of each skipped `info`
    """
    devices = []
    skipped = []
    for device_path in get_devices_paths(bt_dir):
        try:
            devices.extend(bluetooth_devices_factory(device_path))
        except OSError as err:
            skipped.append((device_path, err.strerror or str(err)))
        except (ConfigParserError, ValueError) as err:
            # ConfigParser messages span lines and repeat the path
            reason = str(err).splitlines()[0].replace(repr(device_path), "").strip(" :")
            skipped.append((device_path, f"{type(err).__name__}: {reason}"))
    return devices, skipped


def get_devices(bt_dir):
    """
    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Returns:
        list<BluetoothDevice>: linux registred bluetooths devices, without unreadable ones
            @see `read_devices`
    """
    return read_devices(bt_dir)[0]
