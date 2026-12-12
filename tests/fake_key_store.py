from bt_dualboot.key_store import KeyStore


class FakeKeyStore(KeyStore):
    """In-memory KeyStore for tests: no BlueZ directory, no registry hive, no reged

    Properties:
        writes (list<list<BluetoothDevice>>): devices of every performed (non dry-run) write
        backups (list<tuple>): (backup_path, dry_run, owned_dir) of every backup call
    """

    def __init__(self, name, devices=(), write_error=None):
        """
        Args:
            name (str): kind of 'Linux', 'Windows'; given devices should have it as `source`
            devices (list<BluetoothDevice>)
            write_error (Exception): raised by `write` instead of writing
        """
        self.name = name
        self.devices = list(devices)
        self.write_error = write_error
        self.writes = []
        self.backups = []

    def get_devices(self):
        return list(self.devices)

    def write(self, devices, dry_run=False):
        if self.write_error is not None:
            raise self.write_error
        if dry_run is not True:
            self.writes.append(list(devices))

    def backup(self, backup_path, dry_run, owned_dir=False):
        self.backups.append((backup_path, dry_run, owned_dir))
        return f"{backup_path}/SYSTEM-backup", f"/{self.name}/SYSTEM"
