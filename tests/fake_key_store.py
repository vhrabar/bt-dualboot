from bt_dualboot.key_store import KeyStore


class FakeKeyStore(KeyStore):
    """In-memory KeyStore for tests: no BlueZ directory, no registry hive, no reged

    Properties:
        writes (list<list<BluetoothDevice>>): devices of every performed (non dry-run) write
        backups (list<tuple>): (backup_path, dry_run, owned_dir) of every backup call
        restores (list<tuple>): (backup_file_path, dry_run) of every restore call
        checked_backups (list<str>): backup_file_path of every check_backup call
    """

    def __init__(self, name, devices=(), write_error=None, backup_error=None):
        """
        Args:
            name (str): kind of 'Linux', 'Windows'; given devices should have it as `source`
            devices (list<BluetoothDevice>)
            write_error (Exception): raised by `write` instead of writing
            backup_error (Exception): raised by `check_backup` and `restore`
        """
        self.name = name
        self.devices = list(devices)
        self.write_error = write_error
        self.backup_error = backup_error
        self.writes = []
        self.backups = []
        self.restores = []
        self.checked_backups = []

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

    def check_backup(self, backup_file_path):
        self.checked_backups.append(backup_file_path)
        if self.backup_error is not None:
            raise self.backup_error

    def restore(self, backup_file_path, dry_run):
        self.check_backup(backup_file_path)
        self.restores.append((backup_file_path, dry_run))
        return f"/{self.name}/SYSTEM"
