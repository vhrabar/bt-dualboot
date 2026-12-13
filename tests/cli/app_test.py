import sys

import pytest

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_sync_manager import BtSyncManager
from bt_dualboot.cli import app, tools
from bt_dualboot.windows_registry import InvalidBackupError, RegistryError
from tests.fake_key_store import FakeKeyStore


@pytest.mark.parametrize(
    "mac",
    [
        "ABC",
        "",
        "AABBCCDDEEFF",
        "AA:BB:CC:DD:EE",
        "AA:BB:CC:DD:EE:FF:00",
        "A:BB:CC:DD:EE:FF",
        "AA-BB-CC-DD-EE-FF",
        "AA:BB:CC:DD:EE:GG",
        "AA:BB:CC:DD:EE:FF\n",
        "AA:BB:CC:DD:EE:FF,11:22:33:44:55:66",
    ],
)
def test_sync_rejects_malformed_mac(mac, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--sync", mac])

    with pytest.raises(SystemExit) as exc_info:
        app.parse_argv()

    assert exc_info.value.code == 2
    assert "MAC address must have the format XX:XX:XX:XX:XX:XX" in capsys.readouterr().err


def test_sync_accepts_multiple_macs_case_insensitively(monkeypatch):
    monkeypatch.setattr(
        sys,
        "argv",
        ["bt-dualboot", "--sync", "aa:bb:cc:dd:ee:ff", "11:22:33:aa:BB:cc", "--no-backup"],
    )

    assert app.parse_argv().sync == ["AA:BB:CC:DD:EE:FF", "11:22:33:AA:BB:CC"]


@pytest.mark.parametrize("dry_run", [False, True])
def test_sync_reports_writes_only_when_performed(dry_run, monkeypatch, capsys):
    mac = "AA:BB:CC:DD:EE:FF"
    linux_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="11" * 16, source="Linux"
    )
    windows_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="22" * 16, source="Windows"
    )
    target = FakeKeyStore("Windows", [windows_device])
    manager = BtSyncManager(source=FakeKeyStore("Linux", [linux_device]), target=target)
    monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    args = ["bt-dualboot", "--win", "/test/windows", "--sync", mac.lower(), "--no-backup"]
    if dry_run:
        args.append("--dry-run")
    monkeypatch.setattr(sys, "argv", args)

    app.main()

    stdout, stderr = capsys.readouterr()
    assert stderr == ""
    if dry_run:
        assert target.writes == []
        assert stdout == f"> DRY RUN: push devices {mac}\n"
        assert "successfully" not in stdout
    else:
        assert target.writes == [[windows_device]]
        assert stdout == f"synced {mac} successfully\n"


@pytest.mark.parametrize("command", ["apt install chntpw", "dnf install chntpw", "pacman -S chntpw"])
def test_missing_reged_shows_package_installation_commands(command, monkeypatch):
    monkeypatch.setattr(tools.shutil, "which", lambda executable: None)

    with pytest.raises(SystemExit) as exc_info:
        tools.require_chntpw_package()

    assert "Missing dependency `reged`" in str(exc_info.value)
    assert f"sudo {command}" in str(exc_info.value)


def test_installed_reged_needs_no_installation_hint(monkeypatch, capsys):
    monkeypatch.setattr(tools.shutil, "which", lambda executable: "/usr/bin/reged")

    tools.require_chntpw_package()

    assert capsys.readouterr() == ("", "")


@pytest.fixture
def windows_mounts(monkeypatch):
    """Fakes the auto-discovered Windows mount points"""

    def set_mounts(mount_points):
        locate = lambda: list(mount_points)  # noqa: E731
        monkeypatch.setattr(app, "locate_windows_mount_points", locate)
        monkeypatch.setattr(tools, "locate_windows_mount_points", locate)
        monkeypatch.setattr(app, "require_chntpw_package", lambda: None)

    return set_mounts


@pytest.mark.parametrize(
    "mount_points",
    [[], ["/media/user/Windows"], ["/media/user/Windows 10", "/media/user/Windows 11"]],
)
def test_list_win_mounts_lists_any_number_of_locations(
    mount_points, windows_mounts, monkeypatch, capsys
):
    """--list-win-mounts exits 0 with 0, 1 or 2 Windows mounts and lists them all"""
    windows_mounts(mount_points)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--list-win-mounts"])

    app.main()

    stdout = capsys.readouterr().out
    for mount_point in mount_points:
        assert f" {mount_point}\n" in stdout
    if mount_points == []:
        assert "No Windows partitions found" in stdout


@pytest.mark.parametrize("mount_points", [[], ["/media/user/Windows 10", "/media/user/Windows 11"]])
@pytest.mark.parametrize("command", [["-l"], ["--sync-all", "--no-backup"], ["--sync-all", "--backup"]])
def test_commands_need_univocal_windows_location(mount_points, command, windows_mounts, monkeypatch):
    """-l, --sync, --sync-all and --backup still error when the location is ambiguous"""
    windows_mounts(mount_points)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", *command])

    with pytest.raises(SystemExit) as exc_info:
        app.main()

    assert "Windows locations found, use `--win MOUNT`" in str(exc_info.value.code)


def run_sync_with_failing_import(monkeypatch, error):
    mac = "AA:BB:CC:DD:EE:FF"
    linux_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="11" * 16, source="Linux"
    )
    windows_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="22" * 16, source="Windows"
    )
    manager = BtSyncManager(
        source=FakeKeyStore("Linux", [linux_device]),
        target=FakeKeyStore("Windows", [windows_device], write_error=error),
    )
    monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    argv = ["bt-dualboot", "--win", "/test/windows", "--sync", mac, "--no-backup"]
    monkeypatch.setattr(sys, "argv", argv)
    app.main()


def test_registry_error_is_reported_without_traceback(monkeypatch, capsys):
    """#31: no traceback, non-zero exit, "Nothing changed." and hints"""
    monkeypatch.delenv("DEBUG", raising=False)
    error = RegistryError("The Windows registry /test/windows/SYSTEM is read-only.")

    with pytest.raises(SystemExit) as exc_info:
        run_sync_with_failing_import(monkeypatch, error)

    message = exc_info.value.code
    assert isinstance(message, str), "SystemExit with a message exits with status 1"
    assert message.startswith(
        "ERROR: The Windows registry /test/windows/SYSTEM is read-only.\nNothing changed."
    )
    assert "Fast Startup" in message
    assert "DEBUG=1" in message
    assert "successfully" not in capsys.readouterr().out


def test_registry_error_keeps_traceback_with_debug(monkeypatch):
    """#31: DEBUG=1 re-raises the original RegistryError"""
    monkeypatch.setenv("DEBUG", "1")

    with pytest.raises(RegistryError, match="read-only"):
        run_sync_with_failing_import(monkeypatch, RegistryError("read-only"))


def run_sync_with_backup(monkeypatch, backup_opts, dry_run=False):
    """Runs `--sync MAC <backup_opts>` against fake key stores, returns the target store"""
    mac = "AA:BB:CC:DD:EE:FF"
    linux_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="11" * 16, source="Linux"
    )
    windows_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="22" * 16, source="Windows"
    )
    target = FakeKeyStore("Windows", [windows_device])
    manager = BtSyncManager(source=FakeKeyStore("Linux", [linux_device]), target=target)
    monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    argv = ["bt-dualboot", "--win", "/test/windows", "--sync", mac, *backup_opts]
    if dry_run:
        argv.append("--dry-run")
    monkeypatch.setattr(sys, "argv", argv)
    app.main()
    return target


def test_backup_prints_quoted_restore_command(monkeypatch, capsys):
    """a copy-pasteable restore command, also for paths with spaces"""
    target = run_sync_with_backup(monkeypatch, ["--backup", "/my backups"])

    stdout = capsys.readouterr().out
    assert (
        "  To restore: sudo bt-dualboot --restore '/my backups/SYSTEM-backup' --win /test/windows\n"
        in stdout
    )
    assert target.backups == [("/my backups", False, False)], "a user directory isn't owned"


def test_default_backup_dir_is_owned(monkeypatch):
    target = run_sync_with_backup(monkeypatch, ["--backup"])

    assert target.backups == [(app.DEFAULT_BACKUP_PATH, False, True)]


def test_dry_run_backup_prints_no_restore_command(monkeypatch, capsys):
    run_sync_with_backup(monkeypatch, ["--backup"], dry_run=True)

    assert "To restore" not in capsys.readouterr().out


@pytest.fixture
def read_only_windows(monkeypatch):
    """Makes the writability check fail like on a read-only mount"""
    calls = []

    def refuse(windows_path):
        calls.append(windows_path)
        raise SystemExit("ERROR: The Windows partition /test/windows is mounted read-only.")

    monkeypatch.setattr(app, "require_writable_windows", refuse)
    return calls


@pytest.mark.parametrize("sync_opts", [["--sync", "AA:BB:CC:DD:EE:FF"], ["--sync-all"]])
def test_read_only_windows_stops_before_backup(sync_opts, read_only_windows, monkeypatch):
    """nothing is backed up or written when the partition can't be written"""
    target = FakeKeyStore("Windows")
    manager = BtSyncManager(source=FakeKeyStore("Linux"), target=target)
    monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--win", "/test/windows", *sync_opts, "--backup"])

    with pytest.raises(SystemExit, match="mounted read-only"):
        app.main()

    assert read_only_windows == ["/test/windows"]
    assert target.backups == []
    assert target.writes == []


def test_dry_run_skips_writability_check(read_only_windows, monkeypatch):
    run_sync_with_backup(monkeypatch, ["--backup"], dry_run=True)

    assert read_only_windows == []


def test_list_skips_writability_check(read_only_windows, monkeypatch):
    manager = BtSyncManager(source=FakeKeyStore("Linux"), target=FakeKeyStore("Windows"))
    monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--win", "/test/windows", "-l"])

    app.main()

    assert read_only_windows == []


def run_restore(monkeypatch, opts, target=None):
    """Runs `--restore <opts>` against a fake Windows key store, returns the store"""
    if target is None:
        target = FakeKeyStore("Windows")
    monkeypatch.setattr(app.Application, "_windows_key_store", lambda self: target)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--win", "/test/windows", "--restore", *opts])
    app.main()
    return target


def test_restore_backs_up_to_default_dir_first(monkeypatch, capsys):
    target = run_restore(monkeypatch, ["/backups/SYSTEM-1"])

    assert target.backups == [(app.DEFAULT_BACKUP_PATH, False, True)]
    assert target.restores == [("/backups/SYSTEM-1", False)]
    stdout = capsys.readouterr().out
    assert stdout.index("> BACKUP") < stdout.index("> RESTORE /backups/SYSTEM-1 to /Windows/SYSTEM\n")


def test_restore_backs_up_to_given_dir(monkeypatch):
    target = run_restore(monkeypatch, ["/backups/SYSTEM-1", "--backup", "/elsewhere"])

    assert target.backups == [("/elsewhere", False, False)]


def test_restore_dry_run(monkeypatch, capsys):
    target = run_restore(monkeypatch, ["/backups/SYSTEM-1", "--dry-run"])

    assert target.restores == [("/backups/SYSTEM-1", True)]
    assert target.backups == [(app.DEFAULT_BACKUP_PATH, True, True)]
    assert "> DRY RUN RESTORE /backups/SYSTEM-1 to /Windows/SYSTEM\n" in capsys.readouterr().out


def test_restore_does_not_need_bluez_dir(monkeypatch):
    def no_bluez(self):
        raise AssertionError("a restore must not read Linux keys")

    monkeypatch.setattr(app.Application, "_sync_manager", no_bluez)

    run_restore(monkeypatch, ["/backups/SYSTEM-1"])


@pytest.mark.parametrize("dry_run", [False, True])
def test_invalid_backup_stops_before_backup(dry_run, monkeypatch, capsys):
    """a bad file is rejected before anything is written, without the read-only hints"""
    target = FakeKeyStore(
        "Windows", backup_error=InvalidBackupError("/etc/hostname isn't a Windows registry hive.")
    )
    opts = ["/etc/hostname", *(["--dry-run"] if dry_run else [])]

    with pytest.raises(SystemExit) as exc_info:
        run_restore(monkeypatch, opts, target=target)

    assert exc_info.value.code == "ERROR: /etc/hostname isn't a Windows registry hive.\nNothing changed."
    assert target.backups == []
    assert target.restores == []
    assert "> " not in capsys.readouterr().out


def test_read_only_windows_stops_restore_before_backup(read_only_windows, monkeypatch):
    target = FakeKeyStore("Windows")

    with pytest.raises(SystemExit, match="mounted read-only"):
        run_restore(monkeypatch, ["/backups/SYSTEM-1"], target=target)

    assert read_only_windows == ["/test/windows"]
    assert target.checked_backups == ["/backups/SYSTEM-1"], "the file is checked first"
    assert target.backups == []
    assert target.restores == []


def test_restore_dry_run_skips_writability_check(read_only_windows, monkeypatch):
    run_restore(monkeypatch, ["/backups/SYSTEM-1", "--dry-run"])

    assert read_only_windows == []


@pytest.mark.parametrize(
    "opts, message",
    [
        (["-l"], "`--restore` can't be used alongside with `-l`, `--sync` or `--sync-all`"),
        (["--sync-all"], "`--restore` can't be used alongside with"),
        (["--sync", "AA:BB:CC:DD:EE:FF"], "`--restore` can't be used alongside with"),
        (["--no-backup"], "`--restore` always backs up the current Registry first"),
    ],
)
def test_restore_rejects_other_actions(opts, message, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--restore", "/backups/SYSTEM-1", *opts])

    with pytest.raises(SystemExit) as exc_info:
        app.parse_argv()

    assert exc_info.value.code == 2
    assert message in capsys.readouterr().err


def test_restore_alone_is_a_valid_command(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--restore", "/backups/SYSTEM-1"])

    assert app.parse_argv().restore == "/backups/SYSTEM-1"


def test_json_and_bot_are_exclusive(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "-l", "--json", "--bot"])

    with pytest.raises(SystemExit) as exc_info:
        app.parse_argv()

    assert exc_info.value.code == 2
    assert "`--json` can't be used alongside with `--bot`" in capsys.readouterr().err


def run_json(monkeypatch, capsys, argv, manager=None):
    """Runs the CLI with --json against fake key stores

    Returns:
        (dict, int|None): the parsed stdout and the exit status (None when it completed)
    """
    import json

    if manager is not None:
        monkeypatch.setattr(app.Application, "_sync_manager", lambda self: manager)
        monkeypatch.setattr(app.Application, "_windows_key_store", lambda self: manager.target)
    monkeypatch.setattr(app, "require_chntpw_package", lambda: None)
    monkeypatch.setattr(sys, "argv", ["bt-dualboot", "--json", *argv])

    code = None
    try:
        app.main()
    except SystemExit as err:
        code = err.code

    stdout, stderr = capsys.readouterr()
    return json.loads(stdout), code, stderr


def sync_fixture(mac="AA:BB:CC:DD:EE:FF"):
    linux_device = BluetoothDevice(
        mac=mac, name="Mouse", adapter_mac="11:22:33:44:55:66", pairing_key="11" * 16, source="Linux"
    )
    windows_device = BluetoothDevice(
        mac=mac, adapter_mac="11:22:33:44:55:66", pairing_key="22" * 16, source="Windows"
    )
    return BtSyncManager(
        source=FakeKeyStore("Linux", [linux_device]), target=FakeKeyStore("Windows", [windows_device])
    )


def test_json_sync_with_backup(monkeypatch, capsys):
    manager = sync_fixture()

    document, code, stderr = run_json(
        monkeypatch,
        capsys,
        ["--win", "/test/windows", "--sync", "AA:BB:CC:DD:EE:FF", "--backup", "/b"],
        manager,
    )

    assert code is None
    assert stderr == ""
    assert document["windows_mount"] == "/test/windows"
    assert document["backup"] == {"file": "/b/SYSTEM-backup", "target": "/Windows/SYSTEM"}
    assert [d["mac"] for d in document["synced"]] == ["AA:BB:CC:DD:EE:FF"]
    assert document["synced"][0]["name"] == "Mouse", "the Linux device, which has the name"
    assert manager.target.writes != []


def test_json_unknown_device_is_an_error(monkeypatch, capsys):
    document, code, stderr = run_json(
        monkeypatch,
        capsys,
        ["--win", "/test/windows", "--sync", "00:00:00:00:00:01", "--no-backup"],
        sync_fixture(),
    )

    assert code == 1
    assert stderr == ""
    assert document["error"] == {
        "type": "device_not_found",
        "message": "Can't push 00:00:00:00:00:01! Not found or already in sync!",
    }
    assert "synced" not in document


def test_json_registry_error(monkeypatch, capsys):
    manager = sync_fixture()
    manager.target.write_error = RegistryError(
        "Couldn't write the Windows registry /w/SYSTEM (reged exit code 1)."
    )

    document, code, _ = run_json(
        monkeypatch, capsys, ["--win", "/test/windows", "--sync-all", "--no-backup"], manager
    )

    assert code == 1
    assert document["error"]["type"] == "registry"
    assert (
        document["error"]["message"]
        == "Couldn't write the Windows registry /w/SYSTEM (reged exit code 1)."
    )


def test_json_environment_error(monkeypatch, capsys):
    monkeypatch.setattr(app, "locate_windows_mount_points", lambda: [])
    monkeypatch.setattr(tools, "locate_windows_mount_points", lambda: [])

    document, code, _ = run_json(monkeypatch, capsys, ["-l"])

    assert code == 1
    assert document["windows_mount"] is None
    assert document["error"]["type"] == "environment"
    assert document["error"]["message"].startswith("None Windows locations found")


def test_json_invalid_backup(monkeypatch, capsys):
    target = FakeKeyStore(
        "Windows", backup_error=InvalidBackupError("/etc/hostname isn't a Windows registry hive.")
    )
    manager = BtSyncManager(source=FakeKeyStore("Linux"), target=target)

    document, code, _ = run_json(
        monkeypatch, capsys, ["--win", "/test/windows", "--restore", "/etc/hostname"], manager
    )

    assert code == 1
    assert document["error"] == {
        "type": "invalid_backup",
        "message": "/etc/hostname isn't a Windows registry hive.",
    }
    assert "backup" not in document


def test_json_restore_dry_run(monkeypatch, capsys):
    manager = BtSyncManager(source=FakeKeyStore("Linux"), target=FakeKeyStore("Windows"))

    document, code, _ = run_json(
        monkeypatch, capsys, ["--win", "/test/windows", "--restore", "/b/SYSTEM-1", "--dry-run"], manager
    )

    assert code is None
    assert document["dry_run"] is True
    assert document["backup"] == {
        "file": f"{app.DEFAULT_BACKUP_PATH}/SYSTEM-backup",
        "target": "/Windows/SYSTEM",
    }
    assert document["restored"] == {"file": "/b/SYSTEM-1", "target": "/Windows/SYSTEM"}
