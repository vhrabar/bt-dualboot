import glob
import os

from .bluetooth_device_factory import bluetooth_device_factory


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

    Returns:
        list<str>: kind of ['/var/lib/bluetooths/A4:6B:6C:9D:E2:FB/B4:6B:6C:9D:E2:FB/info', ...]
    """
    return sorted(glob.glob(os.path.join(bt_dir, "**/info"), recursive=True))


def get_devices(bt_dir):
    """
    Args:
        bt_dir (str): BlueZ directory, kind of '/var/lib/bluetooth'

    Returns:
        list<BluetoothDevice>: linux registred bluetooths devices
    """
    return [bluetooth_device_factory(device_path) for device_path in get_devices_paths(bt_dir)]
