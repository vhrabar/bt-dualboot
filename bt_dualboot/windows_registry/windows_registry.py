import os
import re
import shutil
import subprocess
import sys
from configparser import ConfigParser
from datetime import datetime
from tempfile import TemporaryDirectory

WINDOWS10_REGISTRY_PATH = os.path.join("Windows", "System32", "config", "SYSTEM")

# Windows boots from the ControlSet named by SYSTEM\Select\Current; this one is used
# only when it can't be read
FALLBACK_CONTROL_SET = "ControlSet001"

# a hive backup holds secrets: only its owner (root) may read it
BACKUP_DIR_MODE = 0o700
BACKUP_FILE_MODE = 0o600


class RegistryError(Exception):
    """The Windows registry hive couldn't be read or written"""


def warn(message):
    print(f"WARNING: {message}", file=sys.stderr)


def make_private_dir(path, tighten_existing):
    """Creates the directory with BACKUP_DIR_MODE, or checks an existing one

    Args:
        path (str)
        tighten_existing (bool): chmod an existing directory to BACKUP_DIR_MODE
            NOTE: only for a directory owned by this tool: chmod of a directory given
            by the user, kind of /tmp or a home directory, would break it
    """
    if not os.path.isdir(path):
        os.makedirs(path, mode=BACKUP_DIR_MODE)
        # makedirs mode= is reduced by the umask
        os.chmod(path, BACKUP_DIR_MODE)
        return

    if os.stat(path).st_mode & 0o077 == 0:
        return

    if tighten_existing:
        try:
            os.chmod(path, BACKUP_DIR_MODE)
            return
        except OSError as err:
            warn(f"Couldn't make the backup directory {path} private: {err.strerror}.")
            return

    warn(f"The backup directory {path} is accessible to other users; the backup itself is private.")


def tighten_backups(path, reg_filename):
    """Makes backups from older versions, created with the default umask, private

    Args:
        path (str): backup directory
        reg_filename (str): kind of 'SYSTEM', backups are named kind of 'SYSTEM-2026-12-12--10-00-00'
    """
    for filename in os.listdir(path):
        file_path = os.path.join(path, filename)
        if not filename.startswith(reg_filename + "-") or not os.path.isfile(file_path):
            continue
        if os.stat(file_path).st_mode & 0o077 == 0:
            continue
        try:
            os.chmod(file_path, BACKUP_FILE_MODE)
        except OSError as err:
            warn(f"Couldn't make the backup {file_path} private: {err.strerror}.")


def copy_private(source_path, target_path):
    """Copies the file content, creating the target with BACKUP_FILE_MODE

    The target is never readable by others, not even until a chmod after the copy.
    """
    fd = os.open(target_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, BACKUP_FILE_MODE)
    with os.fdopen(fd, "wb") as target, open(source_path, "rb") as source:
        # an existing file keeps its mode on open: tighten it too
        os.fchmod(target.fileno(), BACKUP_FILE_MODE)
        shutil.copyfileobj(source, target)


def is_debug():
    return os.environ.get("DEBUG") == "1"


def subprocess_output_opts():
    if is_debug():
        return {}
    else:
        # fmt: off
        return {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL
        }
        # fmt: on


class WindowsRegistry:
    """
    Represents Windows registry
    """

    def __init__(
        self,
        registry_file_path=None,
        windows_path=None,
        relative_registry_path=WINDOWS10_REGISTRY_PATH,
    ):
        """
        Args:
            registry_file_path (str): full path to registry file
                NOTE: once set `windows_path` and `relative_registry_path` will be ignored

            windows_path (str): mount point of Window partition
                @see_also `registry_file_path`

            relative_registry_path (str): path to `Windows/System32/config/SYSTEM`
                @see_also `registry_file_path`
        """
        self.registry_file_path = registry_file_path
        self.windows_path = windows_path
        self.relative_registry_path = relative_registry_path

        self._current_control_set = None

    @classmethod
    def exchange_prefix(cls):
        """Prefix for import/export using chntpw/reged: should be the same for export and import
        Returns:
            str: prefix
        """
        return "PYTHONCHNTPWEXCHANGE"

    @classmethod
    def with_prefix(cls, key):
        return cls.exchange_prefix() + "\\" + key

    @classmethod
    def reg_file_signature(cls):
        return "Windows Registry Editor Version 5.00"

    def _registry_file(self):
        if self.registry_file_path is not None:
            return self.registry_file_path

        return os.path.join(self.windows_path, self.relative_registry_path)

    def export(self, reg_key):
        """Exports given registry key as text
        Args:
            reg_key (str): key for export
                NOTE:   key should be relative to Hive file. For example, "Select" placed in root of "SYSTEM" file.
                        @see chntpw and reged manuals for details

        Returns:
          (str): content of registry
        """
        with TemporaryDirectory() as temp_dir_name:
            exported_reg_filename = os.path.join(temp_dir_name, "exported.reg")
            # SAMPLE: reged -x ./Windows/System32/config/SYSTEM PREFIX "ControlSet002\Services\...." out.reg
            export_cmd = [
                "reged",
                "-x",
                self._registry_file(),
                self.exchange_prefix(),
                reg_key,
                exported_reg_filename,
            ]
            res = subprocess.run(export_cmd, **subprocess_output_opts())

            # reged exits 0 even when it fails to write the output file
            if res.returncode != 0 or not os.path.exists(exported_reg_filename):
                raise RegistryError(
                    f"Couldn't read the Windows registry {self._registry_file()} "
                    f"(reged exit code {res.returncode})."
                )

            with open(exported_reg_filename) as f:
                # skip first line "Windows Registry Editor Version 5.00" for ConfigParser compability
                exported_text = "".join(f.readlines()[1:])

        if is_debug():
            print("Exported from Windows registry:")
            print(exported_text)

        return exported_text

    def backup(self, backup_path, dry_run, owned_dir=False):
        """Backups Hive file to given path

        The backup is created with mode 0600 in a directory with mode 0700:
        the hive holds secrets.

        Args:
            backup_path (str): path to backup
            dry_run (bool): don't perform actions
            owned_dir (bool): the directory belongs to this tool, kind of the default backup path:
                tighten it, and older backups in it, when they are accessible to others

        Returns:
            (str, str): backup_file_path, target_file_path
        """
        target_file_path = self._registry_file()
        timestamp = datetime.now().strftime("%Y-%m-%d--%H-%M-%S")
        reg_filename = target_file_path.split(os.sep)[-1]
        backup_filename = f"{reg_filename}-{timestamp}"
        backup_file_path = os.path.join(backup_path, backup_filename)

        if dry_run is not True:
            make_private_dir(backup_path, tighten_existing=owned_dir)
            if owned_dir:
                tighten_backups(backup_path, reg_filename)
            copy_private(target_file_path, backup_file_path)

        return backup_file_path, target_file_path

    def export_as_config(self, reg_key):
        """Exports given registry key as `ConfigParser` instance
        Args:
            reg_key (str): key for export
                @see .export

        Returns:
          (ConfigParser): parsed instance
        """

        # registry values are literal: `%` in a value is not an interpolation
        reg_data = ConfigParser(interpolation=None)
        reg_data.read_string(self.export(reg_key))
        return reg_data

    def current_control_set(self):
        """The ControlSet Windows boots from, read from `Select\\Current`

        !cached

        It is `ControlSet002` (or later) after a "Last Known Good" recovery: keys written
        to another ControlSet are ignored by Windows.

        Returns:
            str: kind of 'ControlSet002'; FALLBACK_CONTROL_SET when `Select\\Current` is missing or invalid
        """
        if self._current_control_set is None:
            self._current_control_set = self._read_current_control_set()
        return self._current_control_set

    def _read_current_control_set(self):
        select = self.export_as_config("Select")
        # ConfigParser lower-cases option names; reged keeps the quotes
        current = select.get(self.with_prefix("Select"), '"current"', fallback=None)

        match = re.fullmatch(r"dword:([0-9a-fA-F]{8})", current or "")
        number = int(match.group(1), 16) if match is not None else 0
        if not 1 <= number <= 999:
            warn(
                f"Couldn't read the active ControlSet (Select\\Current={current}) "
                f"from {self._registry_file()}, using {FALLBACK_CONTROL_SET}."
            )
            return FALLBACK_CONTROL_SET

        return f"ControlSet{number:03d}"

    def import_dict(self, data_dict, safe=True, auto_prefix=True):
        """Imports given dict into Windows registry
        Args:
            data_dict (dict):       data for import
            safe (bool):            [default: True] allow same size updates only
            auto_prefix (bool):     [default: True] prepend `.exchange_prefix()` to section keys if missed
                implies `-N -E` arguments to `reged`
        """

        if not os.path.isfile(self._registry_file()):
            raise RegistryError(f"The Windows registry {self._registry_file()} doesn't exist.")

        # reged reports success on a read-only hive but saves nothing
        if not os.access(self._registry_file(), os.W_OK):
            raise RegistryError(f"The Windows registry {self._registry_file()} is read-only.")

        with TemporaryDirectory() as temp_dir_name:
            tmp_filename = os.path.join(temp_dir_name, "for_import.reg")

            with open(tmp_filename, "w") as f:
                print(self.reg_file_signature(), file=f)

                for inp_section_key in data_dict:
                    reg_section_key = inp_section_key
                    if (
                        auto_prefix
                        and reg_section_key[0] != "\\"
                        and reg_section_key.find(self.exchange_prefix()) < 0
                    ):
                        reg_section_key = self.exchange_prefix() + "\\" + reg_section_key

                    print(file=f)
                    print(f"[{reg_section_key}]", file=f)

                    section_data = data_dict[inp_section_key]
                    for key in section_data:
                        print(f"{key}={section_data[key]}", file=f)

            safe_args = []
            if safe is True:
                safe_args = ["-N", "-E"]

            # SAMPLE: reged -I ./Windows/System32/config/SYSTEM PREFIX for_import.reg
            import_cmd = [
                "reged",
                *safe_args,
                "-I",
                "-C",
                self._registry_file(),
                self.exchange_prefix(),
                tmp_filename,
            ]
            res = subprocess.run(import_cmd, **subprocess_output_opts())

            if is_debug():
                print("Importing into Windows registry...")
                with open(tmp_filename) as f:
                    print(f.read())

            os.unlink(tmp_filename)

            # reged -I exits 2 when the hive was saved
            if res.returncode != 2:
                raise RegistryError(
                    f"Couldn't write the Windows registry {self._registry_file()} "
                    f"(reged exit code {res.returncode})."
                )
