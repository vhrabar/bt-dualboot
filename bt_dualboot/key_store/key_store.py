from abc import ABC, abstractmethod


class KeyStore(ABC):
    """A place that holds Bluetooth pairing keys: a Linux root or a Windows registry

    Properties:
        name (str): shown in messages, and equal to the `source` of the devices it returns,
            kind of 'Linux', 'Windows'
    """

    name = None

    @abstractmethod
    def get_devices(self):
        """
        Returns:
            list<BluetoothDevice>: devices paired in this store
        """

    @abstractmethod
    def write(self, devices, dry_run=False):
        """Writes the keys of given devices into this store

        Args:
            devices (list<BluetoothDevice>): devices of this store with updated keys
            dry_run (bool): don't perform actions
        """

    @abstractmethod
    def backup(self, backup_path, dry_run, owned_dir=False):
        """Backs up this store into given directory

        Args:
            backup_path (str): path to backup directory
            dry_run (bool): don't perform actions
            owned_dir (bool): the directory belongs to this tool, kind of the default backup path,
                so its permissions may be changed

        Returns:
            (str, str): backup_file_path, target_file_path
        """

    def restore(self, backup_file_path, dry_run):
        """Puts a backup made by `.backup` back in place

        Args:
            backup_file_path (str)
            dry_run (bool): check, but don't perform actions

        Returns:
            str: target_file_path
        """
        raise NotImplementedError(f"{self.name} key store can't restore a backup")
