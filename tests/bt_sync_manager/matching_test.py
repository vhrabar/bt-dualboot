"""#42: devices are matched per sync unit (adapter MAC, device MAC, key kind)"""

import sys

import pytest

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_linux.key_store import LinuxKeyStore
from bt_dualboot.bt_sync_manager import BtSyncManager, DeviceNotFoundError
from bt_dualboot.bt_windows.key_store import WindowsKeyStore
from bt_dualboot.cli import app
from tests.bt_windows.shared_fixtures import import_scheme
from tests.fake_key_store import FakeKeyStore

# NOTE: fixture `windows_registry` comes from here
from tests.windows_registry.shared_fixtures import *

ADAPTER_A = "A4:6B:6C:9D:E2:FB"
ADAPTER_B = "B4:6B:6C:9D:E2:FB"
ADAPTER_WINDOWS_ONLY = "C4:6B:6C:9D:E2:FB"

TWO_LINUX_ADAPTERS_NO_WINDOWS = "D0:00:00:00:00:01"
TWO_LINUX_ADAPTERS_WINDOWS_ON_A = "D0:00:00:00:00:02"
DUAL_MODE = "D0:00:00:00:00:03"
TWO_WINDOWS_ADAPTERS = "D0:00:00:00:00:04"

DUAL_MODE_LE = {"ltk": "77777777777777777777777777777777", "ediv": 1, "rand": 2}
DUAL_MODE_LE_WINDOWS = {"ltk": "99999999999999999999999999999999", "ediv": 3, "rand": 4}


def write_info(bt_dir, adapter_mac, device_mac, name, link_key=None, le=None):
    """Writes a BlueZ `<bt_dir>/<adapter>/<device>/info`"""
    path = bt_dir / adapter_mac / device_mac / "info"
    path.parent.mkdir(parents=True)
    text = f"[General]\nName={name}\n"
    if link_key is not None:
        text += f"\n[LinkKey]\nKey={link_key}\nType=4\nPINLength=0\n"
    if le is not None:
        text += f"\n[LongTermKey]\nKey={le['ltk']}\nAuthenticated=0\nEncSize=16\nEDiv={le['ediv']}\nRand={le['rand']}\n"
    path.write_text(text)


@pytest.fixture
def linux_store(tmp_path):
    bt_dir = tmp_path / "bluetooth"
    write_info(bt_dir, ADAPTER_A, TWO_LINUX_ADAPTERS_NO_WINDOWS, "Two adapters", link_key="11" * 16)
    write_info(bt_dir, ADAPTER_B, TWO_LINUX_ADAPTERS_NO_WINDOWS, "Two adapters", link_key="22" * 16)
    write_info(bt_dir, ADAPTER_A, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, "Windows on A", link_key="33" * 16)
    write_info(bt_dir, ADAPTER_B, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, "Windows on A", link_key="44" * 16)
    write_info(bt_dir, ADAPTER_A, DUAL_MODE, "Dual mode", link_key="66" * 16, le=DUAL_MODE_LE)
    write_info(bt_dir, ADAPTER_A, TWO_WINDOWS_ADAPTERS, "Two Windows adapters", link_key="AA" * 16)
    return LinuxKeyStore(bt_dir=str(bt_dir))


def windows_device(adapter_mac, mac, pairing_key=None, le=None):
    le = le or {}
    return BluetoothDevice(
        source="Windows",
        adapter_mac=adapter_mac,
        mac=mac,
        pairing_key=pairing_key,
        ltk=le.get("ltk"),
        ediv=le.get("ediv"),
        rand=le.get("rand"),
    )


@pytest.fixture
def windows_store():
    return FakeKeyStore(
        "Windows",
        [
            windows_device(ADAPTER_A, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, pairing_key="55" * 16),
            windows_device(ADAPTER_A, DUAL_MODE, pairing_key="88" * 16),
            windows_device(ADAPTER_A, DUAL_MODE, le=DUAL_MODE_LE_WINDOWS),
            windows_device(ADAPTER_A, TWO_WINDOWS_ADAPTERS, pairing_key="AA" * 16),
            windows_device(ADAPTER_WINDOWS_ONLY, TWO_WINDOWS_ADAPTERS, pairing_key="BB" * 16),
        ],
    )


@pytest.fixture
def manager(linux_store, windows_store):
    return BtSyncManager(source=linux_store, target=windows_store)


def units(devices):
    return [device.unit_key() for device in devices]


class TestListing:
    def test_needs_sync(self, manager):
        assert units(manager.devices_needs_sync()) == [
            (ADAPTER_A, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, "classic"),
            (ADAPTER_A, DUAL_MODE, "classic"),
            (ADAPTER_A, DUAL_MODE, "le"),
        ]

    def test_synced(self, manager):
        """matched on the adapter it shares with Linux; the other Windows pairing is left alone"""
        assert units(manager.devices_both_synced()) == [(ADAPTER_A, TWO_WINDOWS_ADAPTERS, "classic")]

    def test_absent_windows(self, manager):
        """each adapter whose pairing is missing in Windows"""
        assert units(manager.devices_absent_windows()) == [
            (ADAPTER_A, TWO_LINUX_ADAPTERS_NO_WINDOWS, "classic"),
            (ADAPTER_B, TWO_LINUX_ADAPTERS_NO_WINDOWS, "classic"),
            (ADAPTER_B, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, "classic"),
        ]

    def test_without_pairing_key(self, manager):
        assert manager.devices_without_pairingkey() == []

    def test_macs_with_several_units(self, manager):
        assert manager.macs_with_several_units() == {
            TWO_LINUX_ADAPTERS_NO_WINDOWS,
            TWO_LINUX_ADAPTERS_WINDOWS_ON_A,
            DUAL_MODE,
        }

    def test_no_multi_adapter_warning(self, manager, capsys):
        manager.devices_needs_sync()
        assert capsys.readouterr().err == ""

    def test_duplicate_unit_warns_and_keeps_first(self, capsys):
        first = windows_device(ADAPTER_A, DUAL_MODE, pairing_key="01" * 16)
        second = windows_device(ADAPTER_A, DUAL_MODE, pairing_key="02" * 16)
        manager = BtSyncManager(
            source=FakeKeyStore("Linux"), target=FakeKeyStore("Windows", [first, second])
        )

        index = manager._index_devices()

        assert index[(ADAPTER_A, DUAL_MODE, "classic")]["target"] is first
        assert capsys.readouterr().err == (
            f"WARNING: Windows lists {DUAL_MODE} (classic) on adapter {ADAPTER_A} twice, using the first\n"
        )


class TestPush:
    def test_sync_all_never_pushes_device_absent_from_windows(self, manager, windows_store):
        """acceptance: a device paired to two Linux adapters and absent from Windows is never pushed"""
        manager.push(manager.devices_needs_sync())

        written = units(windows_store.writes[0])
        assert all(mac != TWO_LINUX_ADAPTERS_NO_WINDOWS for _, mac, _ in written)
        assert manager.devices_needs_sync() == []

    def test_mac_absent_from_windows_is_not_found(self, manager, windows_store):
        with pytest.raises(DeviceNotFoundError, match=f"Can't push {TWO_LINUX_ADAPTERS_NO_WINDOWS}!"):
            manager.push(TWO_LINUX_ADAPTERS_NO_WINDOWS)
        assert windows_store.writes == []

    def test_mac_pushes_only_adapter_paired_in_windows(self, manager, windows_store):
        manager.push(TWO_LINUX_ADAPTERS_WINDOWS_ON_A)

        [written] = windows_store.writes[0]
        assert written.unit_key() == (ADAPTER_A, TWO_LINUX_ADAPTERS_WINDOWS_ON_A, "classic")
        assert written.pairing_key == "33" * 16, "adapter A's key, not adapter B's"

    def test_mac_pushes_both_keys_of_dual_mode_device(self, manager, windows_store):
        """acceptance: a dual-mode device is listed, and both of its keys sync"""
        manager.push(DUAL_MODE)

        classic, le = windows_store.writes[0]
        assert classic.unit_key() == (ADAPTER_A, DUAL_MODE, "classic")
        assert classic.pairing_key == "66" * 16
        assert le.unit_key() == (ADAPTER_A, DUAL_MODE, "le")
        assert (le.ltk, le.ediv, le.rand) == (
            DUAL_MODE_LE["ltk"],
            DUAL_MODE_LE["ediv"],
            DUAL_MODE_LE["rand"],
        )

    def test_unit_pushes_only_that_unit(self, manager, windows_store):
        le_unit = manager.devices_needs_sync()[2]

        manager.push([le_unit])

        assert units(windows_store.writes[0]) == [(ADAPTER_A, DUAL_MODE, "le")]

    def test_dry_run_returns_units_without_writing(self, manager, windows_store, capsys):
        pushed = manager.push(DUAL_MODE, dry_run=True)

        assert units(pushed) == [(ADAPTER_A, DUAL_MODE, "classic"), (ADAPTER_A, DUAL_MODE, "le")]
        assert all(device.source == "Linux" for device in pushed)
        assert windows_store.writes == []
        assert capsys.readouterr().out == "", "the CLI reports, push() doesn't print"

    def test_push_returns_pushed_units(self, manager, windows_store):
        pushed = manager.push(DUAL_MODE)

        assert units(pushed) == units(windows_store.writes[0])


def test_dual_mode_push_writes_both_keys_into_hive(tmp_path, windows_registry):
    """both keys land in the registry, through reged: the classic value and the LE subkey"""
    bt_dir = tmp_path / "bluetooth"
    write_info(bt_dir, ADAPTER_A, DUAL_MODE, "Dual mode", link_key="66" * 16, le=DUAL_MODE_LE)
    import_scheme(
        windows_registry,
        {ADAPTER_A: {DUAL_MODE: "88" * 16}},
        {ADAPTER_A: {DUAL_MODE: DUAL_MODE_LE_WINDOWS}},
    )
    manager = BtSyncManager(
        source=LinuxKeyStore(bt_dir=str(bt_dir)), target=WindowsKeyStore(windows_registry)
    )

    manager.push(DUAL_MODE)

    hive_devices = {device.kind: device for device in WindowsKeyStore(windows_registry).get_devices()}
    assert hive_devices["classic"].pairing_key == "66" * 16
    le = hive_devices["le"]
    assert (le.ltk, le.ediv, le.rand) == (
        DUAL_MODE_LE["ltk"],
        DUAL_MODE_LE["ediv"],
        DUAL_MODE_LE["rand"],
    )


class TestCliListing:
    @pytest.fixture
    def run_list(self, manager, monkeypatch, capsys):
        def run(*opts):
            monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
            monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
            monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--win", "/test/windows", "-l", *opts])
            app.main()
            return capsys.readouterr().out

        return run

    def test_repeated_macs_show_kind_and_adapter(self, run_list):
        stdout = run_list()

        assert f" [{DUAL_MODE}] Dual mode (classic, adapter {ADAPTER_A})\n" in stdout
        assert f" [{DUAL_MODE}] Dual mode (LE, adapter {ADAPTER_A})\n" in stdout
        assert (
            f" [{TWO_LINUX_ADAPTERS_NO_WINDOWS}] Two adapters (classic, adapter {ADAPTER_B})\n" in stdout
        )
        # listed once: no details
        assert f" [{TWO_WINDOWS_ADAPTERS}] Two Windows adapters\n" in stdout

    def test_bot_keeps_its_format(self, run_list):
        """one line per unit: a dual-mode device gives two identical lines"""
        lines = run_list("--bot").splitlines()

        assert lines.count(f"needs_sync {DUAL_MODE} Dual mode") == 2
        assert f"works {TWO_WINDOWS_ADAPTERS} Two Windows adapters" in lines
