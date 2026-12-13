import os

from bt_dualboot.bt_linux.key_store import LinuxKeyStore

from .shared_fixtures import *


class TestLinuxKeyStore:
    def test_bt_dir_defaults_to_root(self):
        assert LinuxKeyStore().bt_dir == "/var/lib/bluetooth"
        assert LinuxKeyStore(root="/mnt/other").bt_dir == "/mnt/other/var/lib/bluetooth"

    def test_bt_dir_overrides_root(self):
        assert LinuxKeyStore(root="/mnt/other", bt_dir="/tmp/bt").bt_dir == "/tmp/bt"

    def test_name(self):
        assert LinuxKeyStore().name == "Linux"


class TestDevices:
    def test_get_adapters_macs(self, linux_key_store):
        expected = ["A4:6B:6C:9D:E2:FB", "B4:6B:6C:9D:E2:FB"]
        adapters = linux_key_store.get_adapters_macs()
        assert sorted(adapters) == sorted(expected)

    def test_get_adapters_paths(self, bt_linux_sample_01, linux_key_store):
        expected = [
            os.path.join(bt_linux_sample_01, mac) for mac in ["A4:6B:6C:9D:E2:FB", "B4:6B:6C:9D:E2:FB"]
        ]
        adapters = linux_key_store.get_adapters_paths()
        assert sorted(adapters) == sorted(expected)

    def test_get_devices_paths(self, bt_linux_sample_01, linux_key_store):
        sample_list = [
            "A4:6B:6C:9D:E2:FB/A4:BF:C6:D0:E5:FF",
            "A4:6B:6C:9D:E2:FB/B6:C2:D3:E5:F2:0D",
            "A4:6B:6C:9D:E2:FB/C2:9E:1D:E2:3D:A5",
            "A4:6B:6C:9D:E2:FB/D1:8A:4E:71:5D:C1",
            "A4:6B:6C:9D:E2:FB/22:94:90:56:EE:38",
            "A4:6B:6C:9D:E2:FB/C5:9E:1D:E2:3D:A6",
            "A4:6B:6C:9D:E2:FB/E1:5A:7C:3B:9D:01",
            "A4:6B:6C:9D:E2:FB/E2:5A:7C:3B:9D:02",
            "A4:6B:6C:9D:E2:FB/E3:5A:7C:3B:9D:03",
            "B4:6B:6C:9D:E2:FB/A4:80:1D:C5:4F:7E",
            "B4:6B:6C:9D:E2:FB/B8:94:A5:FD:F1:0A",
            "B4:6B:6C:9D:E2:FB/C4:72:B3:6F:82:42",
            "B4:6B:6C:9D:E2:FB/C6:25:25:4A:42:4C",
            "B4:6B:6C:9D:E2:FB/C7:4E:4F:4E:41:4D",
        ]

        expected = [
            os.path.join(bt_linux_sample_01, adapter_device, "info") for adapter_device in sample_list
        ]
        actual = linux_key_store.get_devices_paths()
        assert sorted(expected) == sorted(actual)

    def test_get_devices(self, linux_key_store):
        expected_macs = [
            "A4:BF:C6:D0:E5:FF",
            "B6:C2:D3:E5:F2:0D",
            "C2:9E:1D:E2:3D:A5",
            "D1:8A:4E:71:5D:C1",
            "A4:80:1D:C5:4F:7E",
            "B8:94:A5:FD:F1:0A",
            "C4:72:B3:6F:82:42",
            "22:94:90:56:EE:38",
            "C5:9E:1D:E2:3D:A6",
            "E1:5A:7C:3B:9D:01",
            "E2:5A:7C:3B:9D:02",
            "E3:5A:7C:3B:9D:03",
            "C6:25:25:4A:42:4C",
            "C7:4E:4F:4E:41:4D",
        ]
        actual_macs = [device.mac for device in linux_key_store.get_devices()]
        assert sorted(actual_macs) == sorted(expected_macs)

    def test_get_devices__source(self, linux_key_store):
        for device in linux_key_store.get_devices():
            assert device.is_source_linux()
