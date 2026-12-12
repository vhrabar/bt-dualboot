from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.key_store import KeyStore

from .devices import get_devices


class WindowsKeyStore(KeyStore):
    """Bluetooth pairing keys of a Windows `SYSTEM` registry hive"""

    name = BluetoothDevice.source_windows()

    def __init__(self, windows_registry):
        """
        Args:
            windows_registry (WindowsRegistry)
        """
        self.windows_registry = windows_registry

    def get_devices(self):
        return get_devices(self.windows_registry)

    def write(self, devices, dry_run=False):
        """Imports keys of given devices into the Windows registry

        !updates Windows Hive file

        Classic devices of one adapter share a registry section: their values are merged,
        so each device is written instead of overwriting the previous one.
        """
        for_import = {}
        for device in devices:
            sec_key, value = device.for_win_import()
            for_import.setdefault(sec_key, {}).update(value)

        if dry_run is not True:
            self.windows_registry.import_dict(for_import)

    def backup(self, backup_path, dry_run):
        return self.windows_registry.backup(backup_path, dry_run=dry_run)
