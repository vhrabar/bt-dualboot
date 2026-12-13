"""#40: a stray or malformed `info` file must not abort discovery"""

import os

import pytest

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_linux.bluetooth_device_factory import bluetooth_device_factory
from bt_dualboot.bt_linux.devices import get_devices_paths, read_devices
from bt_dualboot.bt_linux.key_store import LinuxKeyStore
from bt_dualboot.bt_sync_manager import BtSyncManager
from tests.fake_key_store import FakeKeyStore

from .shared_fixtures import *

ADAPTER = "A4:6B:6C:9D:E2:FB"
VALID = "A4:BF:C6:D0:E5:FF"
NO_SECTION_HEADER = "B1:00:00:00:00:01"
BAD_EDIV = "B1:00:00:00:00:02"


def info_path(sample_dir, device_mac):
    return os.path.join(sample_dir, ADAPTER, device_mac, "info")


def test_paths_are_adapter_device_info_only(bt_linux_sample_02_malformed):
    sample = bt_linux_sample_02_malformed
    assert get_devices_paths(sample) == [
        info_path(sample, VALID),
        info_path(sample, NO_SECTION_HEADER),
        info_path(sample, BAD_EDIV),
    ]


def test_read_devices_skips_unparsable(bt_linux_sample_02_malformed):
    sample = bt_linux_sample_02_malformed

    devices, skipped = read_devices(sample)

    assert [device.mac for device in devices] == [VALID]
    assert skipped == [
        (
            info_path(sample, NO_SECTION_HEADER),
            "MissingSectionHeaderError: File contains no section headers.",
        ),
        (info_path(sample, BAD_EDIV), "ValueError: invalid literal for int() with base 10: 'abc'"),
    ]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads files regardless of their mode")
def test_read_devices_skips_unreadable(tmp_path):
    """an unreadable file used to look like a device without keys"""
    path = tmp_path / ADAPTER / VALID / "info"
    path.parent.mkdir(parents=True)
    path.write_text("[LinkKey]\nKey=A43C6BD9E1592C1FFA0DE17F3DB6F38B\n")
    os.chmod(path, 0)

    devices, skipped = read_devices(str(tmp_path))

    assert devices == []
    assert skipped == [(str(path), "Permission denied")]


def test_factory_rejects_non_device_path(bt_linux_sample_02_malformed):
    stray = os.path.join(bt_linux_sample_02_malformed, ADAPTER, VALID, "backup", "info")
    with pytest.raises(ValueError, match="Not a device path"):
        bluetooth_device_factory(stray)


def test_key_store_warns_once_per_entry(bt_linux_sample_02_malformed, capsys):
    store = LinuxKeyStore(bt_dir=bt_linux_sample_02_malformed)

    assert [device.mac for device in store.get_devices()] == [VALID]
    assert [device.mac for device in store.get_devices()] == [VALID]

    warnings = capsys.readouterr().err.splitlines()
    assert warnings == [
        f"WARNING: skipping {info_path(bt_linux_sample_02_malformed, NO_SECTION_HEADER)}: "
        "MissingSectionHeaderError: File contains no section headers.",
        f"WARNING: skipping {info_path(bt_linux_sample_02_malformed, BAD_EDIV)}: "
        "ValueError: invalid literal for int() with base 10: 'abc'",
    ]


def test_valid_devices_still_list_and_sync(bt_linux_sample_02_malformed, capsys):
    """acceptance: one warning per bad entry, and the other devices still list and sync"""
    windows_device = BluetoothDevice(
        mac=VALID, adapter_mac=ADAPTER, pairing_key="00" * 16, source="Windows"
    )
    target = FakeKeyStore("Windows", [windows_device])
    manager = BtSyncManager(source=LinuxKeyStore(bt_dir=bt_linux_sample_02_malformed), target=target)

    assert [device.mac for device in manager.devices_needs_sync()] == [VALID]
    manager.push(VALID)

    assert [device.mac for device in target.writes[0]] == [VALID]
    assert target.writes[0][0].pairing_key == "A43C6BD9E1592C1FFA0DE17F3DB6F38B"
    assert len(capsys.readouterr().err.splitlines()) == 2
