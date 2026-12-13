"""#37: refuse to write to a read-only or hibernated Windows partition"""

import pytest

from bt_dualboot import win_mount
from bt_dualboot.cli import tools


@pytest.fixture
def proc_mounts(tmp_path, monkeypatch):
    """Writes a fake /proc/mounts from raw lines"""

    def write(*lines):
        path = tmp_path / "proc_mounts"
        path.write_text("".join(line + "\n" for line in lines))
        monkeypatch.setattr(win_mount, "PROC_MOUNTS", str(path))

    return write


ROOT = "/dev/nvme0n1p2 / ext4 rw,relatime 0 0"


class Test__mount_of:
    def test_mount_point_itself(self, proc_mounts):
        proc_mounts(ROOT, "/dev/nvme0n1p3 /mnt/win ntfs3 ro,relatime,uid=0 0 0")

        mount = win_mount.mount_of("/mnt/win")

        assert mount.mount_point == "/mnt/win"
        assert mount.fstype == "ntfs3"
        assert mount.is_read_only()

    def test_path_inside_mount(self, proc_mounts):
        proc_mounts(ROOT, "/dev/nvme0n1p3 /mnt/win ntfs3 rw 0 0")
        assert win_mount.mount_of("/mnt/win/Windows").mount_point == "/mnt/win"

    def test_prefix_is_not_a_parent(self, proc_mounts):
        """/mnt/win-ro is not inside /mnt/win"""
        proc_mounts(ROOT, "/dev/nvme0n1p3 /mnt/win ntfs3 ro 0 0")
        assert win_mount.mount_of("/mnt/win-ro").mount_point == "/"

    def test_longest_mount_point_wins(self, proc_mounts):
        proc_mounts(ROOT, "/dev/sda1 /media ext4 ro 0 0", "/dev/sda2 /media/user/Win ntfs3 rw 0 0")
        assert win_mount.mount_of("/media/user/Win").is_read_only() is False

    def test_later_mount_on_same_point_wins(self, proc_mounts):
        proc_mounts(ROOT, "/dev/sda2 /mnt/win ntfs3 rw 0 0", "/dev/sda2 /mnt/win ntfs3 ro 0 0")
        assert win_mount.mount_of("/mnt/win").is_read_only()

    def test_escaped_mount_point(self, proc_mounts):
        proc_mounts(ROOT, "/dev/sda2 /media/user/Windows\\040Drive fuseblk ro 0 0")
        assert win_mount.mount_of("/media/user/Windows Drive").mount_point == "/media/user/Windows Drive"

    def test_ro_is_matched_as_a_whole_option(self, proc_mounts):
        """`errors=remount-ro` doesn't make a mount read-only"""
        proc_mounts("/dev/sda2 / ext4 rw,errors=remount-ro 0 0")
        assert win_mount.mount_of("/mnt").is_read_only() is False

    def test_unreadable_proc_mounts(self, monkeypatch):
        monkeypatch.setattr(win_mount, "PROC_MOUNTS", "/nonexistent/mounts")
        assert win_mount.mount_of("/mnt/win") is None


class Test__is_hibernated:
    @pytest.mark.parametrize(
        "name, header, expected",
        [
            ("hiberfil.sys", b"hibr", True),
            ("hiberfil.sys", b"HIBR", True),
            ("HIBERFIL.SYS", b"HIBR", True),
            ("hiberfil.sys", b"wake", False),
            ("hiberfil.sys", b"RSTR", False),
            ("hiberfil.sys", b"\0\0\0\0", False),
            ("hiberfil.sys", b"", False),
        ],
    )
    def test_header(self, tmp_path, name, header, expected):
        (tmp_path / name).write_bytes(header + b"\0" * 60)
        assert win_mount.is_hibernated(str(tmp_path)) is expected

    def test_no_hiberfil(self, tmp_path):
        assert win_mount.is_hibernated(str(tmp_path)) is False

    def test_missing_partition(self, tmp_path):
        assert win_mount.is_hibernated(str(tmp_path / "missing")) is False


class Test__require_writable_windows:
    def test_read_only_mount_shows_remount_command(self, proc_mounts, tmp_path):
        win = tmp_path / "Windows Drive"
        win.mkdir()
        proc_mounts(ROOT, f"/dev/sda2 {str(win).replace(' ', chr(92) + '040')} ntfs3 ro 0 0")

        with pytest.raises(SystemExit) as exc_info:
            tools.require_writable_windows(str(win))

        message = exc_info.value.code
        assert message.startswith(
            f"ERROR: The Windows partition {win} is mounted read-only.\nNothing changed."
        )
        assert f"sudo mount -o remount,rw '{win}'" in message
        assert "Fast Startup" in message

    def test_hibernated_shows_fast_startup_advice(self, proc_mounts, tmp_path):
        proc_mounts(ROOT)
        (tmp_path / "hiberfil.sys").write_bytes(b"HIBR")

        with pytest.raises(SystemExit) as exc_info:
            tools.require_writable_windows(str(tmp_path))

        message = exc_info.value.code
        assert message.startswith(f"ERROR: Windows is hibernated on {tmp_path}")
        assert "Nothing changed." in message
        assert "Turn off Fast Startup" in message

    def test_writable_partition_passes(self, proc_mounts, tmp_path):
        proc_mounts(ROOT)
        (tmp_path / "hiberfil.sys").write_bytes(b"wake")

        tools.require_writable_windows(str(tmp_path))

    def test_unknown_mount_passes(self, monkeypatch, tmp_path):
        """the write itself still checks os.access(W_OK)"""
        monkeypatch.setattr(win_mount, "PROC_MOUNTS", "/nonexistent/mounts")

        tools.require_writable_windows(str(tmp_path))
