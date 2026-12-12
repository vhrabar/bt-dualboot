import os

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.key_store import KeyStore

from .devices import get_adapters_macs, get_adapters_paths, get_devices, get_devices_paths

RELATIVE_BT_DIR = os.path.join("var", "lib", "bluetooth")


class LinuxKeyStore(KeyStore):
    """BlueZ pairing keys of a Linux root (`<root>/var/lib/bluetooth`)"""

    name = BluetoothDevice.source_linux()

    def __init__(self, root=os.sep, bt_dir=None):
        """
        Args:
            root (str): Linux root, default: the running system
            bt_dir (str): path to the BlueZ directory
                NOTE: once set `root` is ignored; use it for directories outside of a Linux tree
        """
        self.root = root
        self.bt_dir = bt_dir if bt_dir is not None else os.path.join(root, RELATIVE_BT_DIR)

    def get_adapters_macs(self):
        return get_adapters_macs(self.bt_dir)

    def get_adapters_paths(self):
        return get_adapters_paths(self.bt_dir)

    def get_devices_paths(self):
        return get_devices_paths(self.bt_dir)

    def get_devices(self):
        return get_devices(self.bt_dir)

    def write(self, devices, dry_run=False):
        raise NotImplementedError("Writing keys into a Linux key store is not supported yet")

    def backup(self, backup_path, dry_run, owned_dir=False):
        raise NotImplementedError("Backing up a Linux key store is not supported yet")
