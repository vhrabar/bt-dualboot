"""registry backups hold secrets, they must be private"""

import os
import stat

from pytest import fixture

from bt_dualboot.windows_registry import WindowsRegistry

from .shared_fixtures import *


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@fixture
def default_umask():
    """Typical umask: new files 0644, new directories 0755"""
    previous = os.umask(0o022)
    yield
    os.umask(previous)


@fixture
def hive(tmp_path):
    """Hive file readable by everybody, like on most NTFS mounts"""
    path = tmp_path / "win" / "SYSTEM"
    path.parent.mkdir()
    path.write_bytes(b"regf" + b"\0" * 1020)
    os.chmod(path, 0o777)
    return WindowsRegistry(str(path))


def test_new_backup_is_private(hive, tmp_path, default_umask):
    backup_dir = tmp_path / "backup" / "bt-dualboot"

    backup_file, target_file = hive.backup(str(backup_dir), dry_run=False)

    assert mode_of(backup_dir) == 0o700
    assert mode_of(backup_file) == 0o600
    with open(backup_file, "rb") as backup, open(target_file, "rb") as target:
        assert backup.read() == target.read()


def test_backup_overwrites_existing_file_privately(hive, tmp_path, default_umask):
    """two backups within the same second share the file name"""
    backup_dir = tmp_path / "backup"
    backup_file, _ = hive.backup(str(backup_dir), dry_run=True)
    backup_dir.mkdir(mode=0o700)
    with open(backup_file, "wb") as f:
        f.write(b"old")
    os.chmod(backup_file, 0o644)

    hive.backup(str(backup_dir), dry_run=False)

    assert mode_of(backup_file) == 0o600
    assert os.path.getsize(backup_file) == 1024


def test_owned_dir_is_tightened(hive, tmp_path, default_umask):
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir(mode=0o755)
    os.chmod(backup_dir, 0o755)
    old_backup = backup_dir / "SYSTEM-2026-01-01--00-00-00"
    old_backup.write_bytes(b"old")
    os.chmod(old_backup, 0o644)
    unrelated = backup_dir / "notes.txt"
    unrelated.write_text("keep")
    os.chmod(unrelated, 0o644)

    hive.backup(str(backup_dir), dry_run=False, owned_dir=True)

    assert mode_of(backup_dir) == 0o700
    assert mode_of(old_backup) == 0o600, "backups of older versions are made private"
    assert mode_of(unrelated) == 0o644, "other files are left alone"


def test_user_dir_is_left_alone_with_warning(hive, tmp_path, default_umask, capsys):
    """--backup /tmp must not chmod /tmp"""
    backup_dir = tmp_path / "shared"
    backup_dir.mkdir()
    os.chmod(backup_dir, 0o1777)

    backup_file, _ = hive.backup(str(backup_dir), dry_run=False)

    assert mode_of(backup_dir) == 0o1777
    assert mode_of(backup_file) == 0o600
    assert "accessible to other users" in capsys.readouterr().err


def test_private_user_dir_needs_no_warning(hive, tmp_path, default_umask, capsys):
    backup_dir = tmp_path / "private"
    backup_dir.mkdir(mode=0o700)

    hive.backup(str(backup_dir), dry_run=False)

    assert capsys.readouterr().err == ""


def test_owned_dir_chmod_failure_warns(hive, tmp_path, default_umask, monkeypatch, capsys):
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()
    os.chmod(backup_dir, 0o755)
    real_chmod = os.chmod

    def failing_chmod(path, mode, *args, **kwargs):
        if str(path) == str(backup_dir):
            raise PermissionError(1, "Operation not permitted")
        return real_chmod(path, mode, *args, **kwargs)

    monkeypatch.setattr(os, "chmod", failing_chmod)

    backup_file, _ = hive.backup(str(backup_dir), dry_run=False, owned_dir=True)

    assert "Couldn't make the backup directory" in capsys.readouterr().err
    assert mode_of(backup_file) == 0o600


def test_dry_run_creates_nothing(hive, tmp_path):
    backup_dir = tmp_path / "backup"

    backup_file, _ = hive.backup(str(backup_dir), dry_run=True)

    assert not backup_dir.exists()
    assert not os.path.exists(backup_file)
