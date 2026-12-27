import json
import shutil
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_linux.key_store import LinuxKeyStore
from bt_dualboot.cli import app, tools
from bt_dualboot.windows_registry import WINDOWS10_REGISTRY_PATH, WindowsRegistry

ADAPTER = "00:00:00:00:00:01"
MAC = "00:00:00:00:00:02"
OLD_KEY = "11" * 16
NEW_KEY = "AB" * 16


@pytest.fixture
def bond(tmp_path, monkeypatch):
    store = LinuxKeyStore(bt_dir=str(tmp_path / "bluez"))
    info = tmp_path / "bluez" / ADAPTER / MAC / "info"
    info.parent.mkdir(parents=True)
    original = (
        f"[General]\r\nName=Example Headphones\r\nTrusted=true\r\n\r\n"
        f"[LinkKey]\r\nKey={OLD_KEY}\r\nType=8\r\nPINLength=0\r\n\r\n"
        f"[LongTermKey]\r\nKey={'CC' * 16}\r\nEDiv=0\r\nRand=0\r\n"
    ).encode()
    info.write_bytes(original)
    windows = BluetoothDevice(mac=MAC, adapter_mac=ADAPTER, pairing_key=NEW_KEY, source="Windows")
    windows_le = BluetoothDevice(mac=MAC, adapter_mac=ADAPTER, ltk="DD" * 16, source="Windows")
    registry = Mock()
    windows_store = Mock()
    windows_store.get_devices.return_value = [windows, windows_le]
    monkeypatch.setattr(app, "LinuxKeyStore", lambda: store)
    monkeypatch.setattr(app.Application, "_windows_registry", lambda self: registry)
    monkeypatch.setattr(app.Application, "_windows_key_store", lambda self: windows_store)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    daemon_stopped = Mock()
    monkeypatch.setattr(app, "require_bluez_stopped", daemon_stopped)
    backup_dir = tmp_path / "backup"
    args = [
        "bt-dualboot",
        "--win",
        "/test/windows",
        "--pull",
        MAC,
        "--backup",
        str(backup_dir),
        "--json",
    ]
    monkeypatch.setattr(sys, "argv", args)
    return SimpleNamespace(
        info=info,
        original=original,
        registry=registry,
        windows_store=windows_store,
        daemon_stopped=daemon_stopped,
        backup_dir=backup_dir,
        args=args,
    )


def test_pull_updates_only_classic_key_and_backs_up_original(bond, capsys):
    app.main()

    assert bond.info.read_bytes() == bond.original.replace(OLD_KEY.encode(), NEW_KEY.encode())
    (backup,) = bond.backup_dir.glob("bluez-*/info")
    assert backup.read_bytes() == bond.original
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    assert stat.S_IMODE(backup.parent.stat().st_mode) == 0o700
    bond.daemon_stopped.assert_called_once()
    bond.registry.require_clean_source.assert_called_once()
    bond.windows_store.write.assert_not_called()
    output = capsys.readouterr().out
    assert OLD_KEY not in output
    assert NEW_KEY not in output
    assert json.loads(output)["imported"]["backup"] == str(backup)

    app.main()
    assert json.loads(capsys.readouterr().out)["imported"]["changed"] is False
    assert list(bond.backup_dir.glob("bluez-*/info")) == [backup]


def test_pull_dry_run_creates_neither_backup_nor_new_record(bond, capsys):
    bond.args.append("--dry-run")

    app.main()

    assert bond.info.read_bytes() == bond.original
    assert not bond.backup_dir.exists()
    bond.daemon_stopped.assert_not_called()
    output = json.loads(capsys.readouterr().out)
    assert output["dry_run"] is True
    assert output["imported"]["changed"] is False


def test_pull_refuses_classic_bond_on_a_different_adapter(bond, capsys):
    bond.windows_store.get_devices.return_value[0].adapter_mac = "00:00:00:00:00:03"

    with pytest.raises(SystemExit):
        app.main()

    assert json.loads(capsys.readouterr().out)["error"]["type"] == "device_not_found"
    assert bond.info.read_bytes() == bond.original
    assert not bond.backup_dir.exists()


def test_pull_refuses_to_write_if_bluez_is_running(bond, capsys):
    bond.daemon_stopped.side_effect = tools.Halt("Stop bluetoothd before importing a bond.")

    with pytest.raises(SystemExit):
        app.main()

    assert json.loads(capsys.readouterr().out)["error"]["type"] == "environment"
    assert bond.info.read_bytes() == bond.original
    assert not bond.backup_dir.exists()


def test_pull_refuses_debug_output(bond, monkeypatch, capsys):
    monkeypatch.setenv("DEBUG", "1")

    with pytest.raises(SystemExit):
        app.main()

    assert "unset DEBUG" in capsys.readouterr().err
    bond.registry.require_clean_source.assert_not_called()


def test_pull_reads_the_active_control_set_from_a_read_only_hive(tmp_path, bond, capsys, monkeypatch):
    windows = tmp_path / "windows"
    hive_path = windows / WINDOWS10_REGISTRY_PATH
    hive_path.parent.mkdir(parents=True)
    blank = Path(__file__).parents[1] / "windows_registry/data_samples/SYSTEM_BLANK"
    shutil.copyfile(blank, hive_path)
    hive = WindowsRegistry(registry_file_path=str(hive_path))
    path = r"Services\BTHPORT\Parameters\Keys" + "\\" + ADAPTER.replace(":", "").lower()
    key_name = f'"{MAC.replace(":", "").lower()}"'
    hive.import_dict(
        {
            "Select": {'"Current"': "dword:00000002"},
            "ControlSet001\\" + path: {key_name: "hex:" + ",".join(["22"] * 16)},
            "ControlSet002\\" + path: {key_name: "hex:" + ",".join(["ab"] * 16)},
        },
        safe=False,
    )
    hive_path.chmod(0o400)
    previous_hive = hive_path.read_bytes()

    monkeypatch.setattr(app.Application, "_windows_registry", lambda self: hive)
    monkeypatch.setattr(app.Application, "_windows_key_store", lambda self: app.WindowsKeyStore(hive))
    bond.args[2] = str(windows)

    app.main()

    assert hive_path.read_bytes() == previous_hive
    assert bond.info.read_bytes() == bond.original.replace(OLD_KEY.encode(), NEW_KEY.encode())
    assert json.loads(capsys.readouterr().out)["imported"]["changed"] is True
