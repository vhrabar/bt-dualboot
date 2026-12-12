import os

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_windows.key_store import WindowsKeyStore

# NOTE: fixtures `windows_registry`, `import_devices`, `test_scheme` come from here
from .shared_fixtures import *

ADAPTER_MAC = "A4:6B:6C:9D:E2:FB"
NEW_KEY = "0123456789ABCDEF0123456789ABCDEF"


def keys_by_mac(store):
    return {device.mac: device.pairing_key for device in store.get_devices()}


def classic_device(mac):
    return BluetoothDevice(mac=mac, adapter_mac=ADAPTER_MAC, pairing_key=NEW_KEY)


def test_name(windows_registry):
    assert WindowsKeyStore(windows_registry).name == "Windows"


def test_get_devices(windows_registry, import_devices):
    devices = WindowsKeyStore(windows_registry).get_devices()
    assert len(devices) > 0
    assert all(device.is_source_windows() for device in devices)


def test_write_merges_devices_of_one_adapter(windows_registry, import_devices):
    """classic devices sharing an adapter section are all written (#25)"""
    store = WindowsKeyStore(windows_registry)
    store.write([classic_device("A4:BF:C6:D0:E5:FF"), classic_device("C2:9E:1D:E2:3D:A5")])

    keys = keys_by_mac(store)
    assert keys["A4:BF:C6:D0:E5:FF"] == NEW_KEY
    assert keys["C2:9E:1D:E2:3D:A5"] == NEW_KEY


def test_write_dry_run_changes_nothing(windows_registry, import_devices):
    store = WindowsKeyStore(windows_registry)
    before = keys_by_mac(store)

    store.write([classic_device("A4:BF:C6:D0:E5:FF")], dry_run=True)

    assert keys_by_mac(store) == before


def test_backup_copies_hive(windows_registry, tmp_path):
    backup_file, target_file = WindowsKeyStore(windows_registry).backup(str(tmp_path), dry_run=False)

    assert target_file == windows_registry.registry_file_path
    assert os.path.dirname(backup_file) == str(tmp_path)
    assert os.path.getsize(backup_file) == os.path.getsize(target_file)
