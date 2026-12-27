import fcntl
import os
import re
import stat
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile, mkdtemp

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.key_store import KeyStore

from .devices import MAC_DIR_RE, get_adapters_macs, get_adapters_paths, get_devices_paths, read_devices

RELATIVE_BT_DIR = os.path.join("var", "lib", "bluetooth")
LINK_KEY = re.compile(rb"[0-9a-fA-F]{32}")
LINK_KEY_SECTION = re.compile(rb"(?ms)^\[LinkKey\][ \t]*\r?\n.*?(?=^\[|\Z)")
LINK_KEY_ENTRY = re.compile(rb"(?m)^Key[ \t]*=[ \t]*([0-9a-fA-F]{32})[ \t]*\r?$")


class LinuxBondError(Exception):
    """A BlueZ pairing record cannot be safely updated."""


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
        self._warned_paths = set()

    def get_adapters_macs(self):
        return get_adapters_macs(self.bt_dir)

    def get_adapters_paths(self):
        return get_adapters_paths(self.bt_dir)

    def get_devices_paths(self):
        return get_devices_paths(self.bt_dir)

    def get_devices(self):
        """
        Returns:
            list<BluetoothDevice>: readable devices; each skipped one is warned about on stderr,
                once per store, though a sync reads the devices several times
        """
        devices, skipped = read_devices(self.bt_dir)
        for path, reason in skipped:
            if path not in self._warned_paths:
                self._warned_paths.add(path)
                print(f"WARNING: skipping {path}: {reason}", file=sys.stderr)
        return devices

    def import_classic(self, device, backup_path, dry_run=False):
        """Update one existing BlueZ Classic bond while bluetoothd is stopped.

        Return the target path, backup path (if written), and whether the key differs.
        """
        if not all(MAC_DIR_RE.fullmatch(address or "") for address in (device.adapter_mac, device.mac)):
            raise LinuxBondError("Invalid Bluetooth adapter or device address.")
        key = (device.pairing_key or "").encode("ascii", errors="replace")
        if not LINK_KEY.fullmatch(key):
            raise LinuxBondError("The Windows Classic bond does not contain a 16-byte link key.")

        directory = Path(self.bt_dir) / device.adapter_mac / device.mac
        target = directory / "info"
        if directory.parent.is_symlink():
            raise LinuxBondError("The BlueZ adapter path is a symlink.")

        directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(directory_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            with os.fdopen(os.open("info", flags, dir_fd=directory_fd), "rb") as current_file:
                if not stat.S_ISREG(os.fstat(current_file.fileno()).st_mode):
                    raise LinuxBondError("The BlueZ info path is not a regular file.")
                current = current_file.read()

            sections = list(LINK_KEY_SECTION.finditer(current))
            fields = list(LINK_KEY_ENTRY.finditer(sections[0].group())) if len(sections) == 1 else []
            if len(fields) != 1:
                raise LinuxBondError("The BlueZ record needs exactly one existing Classic link key.")
            field = fields[0]
            if field.group(1).upper() == key.upper():
                return target, None, False
            if dry_run:
                return target, None, True

            backup_dir = Path(backup_path)
            backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            backup = Path(mkdtemp(prefix="bluez-", dir=backup_dir)) / "info"
            backup_fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(backup_fd, "wb") as snapshot:
                os.fchmod(snapshot.fileno(), 0o600)
                snapshot.write(current)
                snapshot.flush()
                os.fsync(snapshot.fileno())

            start = sections[0].start() + field.start(1)
            end = sections[0].start() + field.end(1)
            temporary_path = None
            try:
                with NamedTemporaryFile(dir=directory, delete=False) as temporary:
                    temporary_path = Path(temporary.name)
                    temporary.write(current[:start] + key.upper() + current[end:])
                    temporary.flush()
                    os.fsync(temporary.fileno())
                os.replace(temporary_path, target)
                os.fsync(directory_fd)
            except OSError as err:
                raise LinuxBondError(
                    f"Couldn't finish updating {target}. The previous record was saved in {backup}."
                ) from err
            finally:
                if temporary_path is not None:
                    temporary_path.unlink(missing_ok=True)
            return target, backup, True
        finally:
            os.close(directory_fd)

    def write(self, devices, dry_run=False):
        raise NotImplementedError("Writing keys into a Linux key store is not supported yet")

    def backup(self, backup_path, dry_run, owned_dir=False):
        raise NotImplementedError("Backing up a Linux key store is not supported yet")
