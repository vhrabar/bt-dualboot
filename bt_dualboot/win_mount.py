import glob
import os
import re
from typing import NamedTuple

from .windows_registry import WINDOWS10_REGISTRY_PATH

PROC_MOUNTS = "/proc/mounts"
HIBERFIL_NAME = "hiberfil.sys"


def decode_mount_point(raw_mount_point):
    """Decodes octal escapes used by /proc/mounts

    The kernel escapes space, tab, newline and backslash in mount points
    as \\040, \\011, \\012 and \\134.

    Args:
        raw_mount_point (str): kind of '/media/user/Windows\\040Drive'

    Returns:
        str: kind of '/media/user/Windows Drive'
    """
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match.group(1), 8)), raw_mount_point)


class MountEntry(NamedTuple):
    """One line of /proc/mounts"""

    source: str
    mount_point: str
    fstype: str
    options: frozenset

    def is_read_only(self):
        return "ro" in self.options


def read_proc_mounts():
    """
    Returns:
        list<MountEntry>: mounts in /proc/mounts order (a later mount hides an earlier one)
    """
    entries = []
    with open(PROC_MOUNTS) as f:
        for line in f:
            fields = line.split(" ")
            if len(fields) < 4:
                continue
            source, raw_mount_point, fstype, options = fields[:4]
            entries.append(
                MountEntry(
                    source=source,
                    mount_point=decode_mount_point(raw_mount_point),
                    fstype=fstype,
                    options=frozenset(options.split(",")),
                )
            )
    return entries


def mounts_to_try():
    return [
        entry.mount_point
        for entry in read_proc_mounts()
        if entry.source.find("/dev") == 0 and entry.source.find("/dev/loop") != 0
    ]


def mount_of(path):
    """The mount a path lives on: the longest mount point containing it

    Works for `--win` pointing inside a partition, not only at its mount point.

    Args:
        path (str)

    Returns:
        MountEntry|None: None when /proc/mounts can't be read or has no matching mount
    """
    real_path = os.path.realpath(path)
    try:
        entries = read_proc_mounts()
    except OSError:
        return None

    found = None
    for entry in entries:
        mount_point = entry.mount_point
        inside = real_path == mount_point or real_path.startswith(mount_point.rstrip(os.sep) + os.sep)
        # `>=`: of two mounts at one point, the later one is visible
        if inside and (found is None or len(mount_point) >= len(found.mount_point)):
            found = entry
    return found


def is_hibernated(windows_path):
    """Whether Windows was hibernated, or shut down with Fast Startup, on this partition

    Windows then resumes with its own copy of the registry, and changes made from Linux are
    lost or corrupt the partition. `hiberfil.sys` starts with `hibr` (or `HIBR`) in that case,
    and with `wake`, `RSTR` or zeros otherwise.

    Args:
        windows_path (str): mount point of the Windows partition

    Returns:
        bool: False when there is no readable hiberfil.sys
    """
    try:
        names = os.listdir(windows_path)
    except OSError:
        return False

    for name in names:
        if name.lower() != HIBERFIL_NAME:
            continue
        try:
            with open(os.path.join(windows_path, name), "rb") as f:
                signature = f.read(4)
        except OSError:
            return False
        return signature.lower() == b"hibr"

    return False


def locate_windows_mount_points():
    win_mount_points = []
    for mount_point in mounts_to_try():
        # escape glob metacharacters in labels like "Windows [C]"
        result = glob.glob(os.path.join(glob.escape(mount_point), WINDOWS10_REGISTRY_PATH))
        if len(result) == 1:
            win_mount_points.append(mount_point)

    return win_mount_points
