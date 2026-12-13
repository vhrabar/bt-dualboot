"""#44: --restore puts a backup back, only when it's a backup of this hive"""

import os
import stat

import pytest
from pytest import fixture

from bt_dualboot.windows_registry import InvalidBackupError, RegistryError, WindowsRegistry


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def hive_bytes(fill):
    return b"regf" + fill * 1020


@fixture
def hive_path(tmp_path):
    path = tmp_path / "win" / "SYSTEM"
    path.parent.mkdir()
    path.write_bytes(hive_bytes(b"\1"))
    os.chmod(path, 0o644)
    return path


@fixture
def registry(hive_path):
    return WindowsRegistry(str(hive_path))


@fixture
def backup_path(tmp_path):
    path = tmp_path / "SYSTEM-2026-12-12--10-00-00"
    path.write_bytes(hive_bytes(b"\2"))
    os.chmod(path, 0o600)
    return path


def test_restore_replaces_hive(registry, hive_path, backup_path):
    target = registry.restore(str(backup_path), dry_run=False)

    assert target == str(hive_path)
    assert hive_path.read_bytes() == backup_path.read_bytes()


def test_restore_keeps_hive_mode(registry, hive_path, backup_path):
    """the private mode of the backup doesn't spread to the hive"""
    registry.restore(str(backup_path), dry_run=False)

    assert mode_of(hive_path) == 0o644


def test_restore_leaves_no_temp_file(registry, hive_path, backup_path):
    registry.restore(str(backup_path), dry_run=False)

    assert os.listdir(hive_path.parent) == ["SYSTEM"]


def test_dry_run_changes_nothing(registry, hive_path, backup_path):
    before = hive_path.read_bytes()

    target = registry.restore(str(backup_path), dry_run=True)

    assert target == str(hive_path)
    assert hive_path.read_bytes() == before


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize(
    "content, message",
    [
        (b"not a hive at all" + b"\0" * 1007, "isn't a Windows registry hive"),
        (b"", "isn't a Windows registry hive"),
        (hive_bytes(b"\2")[:512], "has 512 bytes, but the Windows registry"),
        (hive_bytes(b"\2") + b"\0", "has 1025 bytes, but the Windows registry"),
    ],
)
def test_invalid_backup_is_rejected(registry, hive_path, tmp_path, content, message, dry_run):
    before = hive_path.read_bytes()
    bad = tmp_path / "bad"
    bad.write_bytes(content)

    with pytest.raises(InvalidBackupError, match=message):
        registry.restore(str(bad), dry_run=dry_run)

    assert hive_path.read_bytes() == before
    assert os.listdir(hive_path.parent) == ["SYSTEM"]


def test_size_message_names_the_causes(registry, tmp_path):
    bad = tmp_path / "bad"
    bad.write_bytes(b"regf")

    with pytest.raises(InvalidBackupError, match="another hive, or Windows has changed the hive since"):
        registry.check_backup(str(bad))


def test_missing_backup_is_rejected(registry, tmp_path):
    with pytest.raises(InvalidBackupError, match="isn't a file"):
        registry.check_backup(str(tmp_path / "missing"))


def test_directory_is_rejected(registry, tmp_path):
    with pytest.raises(InvalidBackupError, match="isn't a file"):
        registry.check_backup(str(tmp_path))


def test_unreadable_backup_is_rejected(registry, backup_path, monkeypatch):
    real_open = open

    def failing_open(path, *args, **kwargs):
        if str(path) == str(backup_path):
            raise PermissionError(13, "Permission denied")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr("builtins.open", failing_open)

    with pytest.raises(InvalidBackupError, match=r"Couldn't read .*: Permission denied"):
        registry.check_backup(str(backup_path))


def test_missing_hive_is_a_registry_error(tmp_path, backup_path):
    registry = WindowsRegistry(str(tmp_path / "nowhere" / "SYSTEM"))

    with pytest.raises(RegistryError, match="doesn't exist") as exc_info:
        registry.check_backup(str(backup_path))

    assert not isinstance(exc_info.value, InvalidBackupError)


def test_failed_replace_keeps_hive_and_cleans_up(registry, hive_path, backup_path, monkeypatch):
    before = hive_path.read_bytes()

    def failing_replace(src, dst):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(os, "replace", failing_replace)

    with pytest.raises(
        RegistryError, match=r"Couldn't replace the Windows registry .*: Read-only file system"
    ):
        registry.restore(str(backup_path), dry_run=False)

    assert hive_path.read_bytes() == before
    assert os.listdir(hive_path.parent) == ["SYSTEM"]


def test_restore_after_real_backup(registry, hive_path, tmp_path):
    """round trip: a backup made by .backup restores the hive byte for byte"""
    original = hive_path.read_bytes()
    backup_file, _ = registry.backup(str(tmp_path / "backups"), dry_run=False)
    hive_path.write_bytes(hive_bytes(b"\3"))

    registry.restore(backup_file, dry_run=False)

    assert hive_path.read_bytes() == original
