from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.key_store import KeyStore

from .devices import bt_keys_path, get_devices
from .serialize import devices_to_import_dict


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

        Raises:
            RegistryError
        """
        for_import = devices_to_import_dict(devices, bt_keys_path(self.windows_registry))

        if dry_run is not True:
            self.windows_registry.import_dict(for_import)

    def backup(self, backup_path, dry_run, owned_dir=False):
        return self.windows_registry.backup(backup_path, dry_run=dry_run, owned_dir=owned_dir)
