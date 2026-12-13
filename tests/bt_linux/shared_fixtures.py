import os

from pytest import fixture

from bt_dualboot.bt_linux.key_store import LinuxKeyStore


@fixture
def bt_linux_samples_dir():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_samples")


@fixture
def bt_linux_sample_01(bt_linux_samples_dir):
    return os.path.join(bt_linux_samples_dir, "bt_sample_01")


@fixture
def linux_key_store(bt_linux_sample_01):
    """LinuxKeyStore over `bt_sample_01`, laid out like /var/lib/bluetooth"""
    return LinuxKeyStore(bt_dir=bt_linux_sample_01)


@fixture
def bt_linux_sample_02_malformed(bt_linux_samples_dir):
    """One valid device next to a stray, a malformed and an invalid entry (#40)

    A4:6B:6C:9D:E2:FB/
        A4:BF:C6:D0:E5:FF/info          valid
        A4:BF:C6:D0:E5:FF/backup/info   stray copy, one level too deep: not a device
        B1:00:00:00:00:01/info          no section header
        B1:00:00:00:00:02/info          EDiv=abc
        cache/A4:BF:C6:D0:E5:FF         BlueZ cache: not a device
        settings                        BlueZ adapter settings: not a device
    """
    return os.path.join(bt_linux_samples_dir, "bt_sample_02_malformed")
