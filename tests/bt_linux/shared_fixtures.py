from pytest import fixture
import os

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
