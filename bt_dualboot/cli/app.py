import os
import re
import shlex
import sys
from argparse import ArgumentParser, ArgumentTypeError
from configparser import Error as ConfigParserError
from contextlib import contextmanager

from bt_dualboot.__meta__ import APP_NAME, __version__
from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_linux.key_store import LinuxBondError, LinuxKeyStore
from bt_dualboot.bt_sync_manager import BtSyncManager, DeviceNotFoundError
from bt_dualboot.bt_windows.key_store import WindowsKeyStore
from bt_dualboot.win_mount import locate_windows_mount_points
from bt_dualboot.windows_registry import InvalidBackupError, RegistryError, WindowsRegistry

from .reporter import JsonReporter, TextReporter
from .tools import (
    Halt,
    is_debug,
    require_bluez_stopped,
    require_bt_dir_access,
    require_chntpw_package,
    require_linux,
    require_univocal_windows_location,
    require_writable_windows,
)

DEFAULT_BACKUP_PATH = os.path.join(os.sep, "var", "backup", "bt-dualboot")


def mac_str(argument_value):
    value = argument_value.upper()
    if re.fullmatch(r"(?:[A-F0-9]{2}:){5}[A-F0-9]{2}", value) is None:
        raise ArgumentTypeError(
            "MAC address must have the format XX:XX:XX:XX:XX:XX "
            "(hex digits 0-9, A-F); use spaces to separate addresses."
        )
    return value


def _argv_parser():
    arg_parser = ArgumentParser(
        prog=APP_NAME,
        description=f"Sync Bluetooth pairing keys between Linux and Windows (v{__version__})",
    )

    # fmt: off
    args_list    = arg_parser.add_argument_group("List resources")
    args_sync    = arg_parser.add_argument_group("Sync keys")
    args_backup  = arg_parser.add_argument_group("Backup and restore")

    arg_parser   .add_argument("--version",             help="print version",                                action="store_true")
    args_list    .add_argument("-l", "--list",          help="[root required] list bluetooth devices",        action="store_true")
    args_list    .add_argument("--list-win-mounts",     help="list mounted Windows locations",                action="store_true")
    args_list    .add_argument("--json",                help="JSON output for scripts (every command)",       action="store_true")
    args_list    .add_argument("--bot",                 help="legacy line output (-l, --sync-all), use --json",
                                                                                                              action="store_true")
    args_sync    .add_argument("--dry-run",             help="print actions to do without invocation",        action="store_true")
    args_sync    .add_argument("--win",                 help="Windows mount point (advanced usage)",          nargs=1,   metavar="MOUNT")
    args_sync    .add_argument("--sync",                help="[root required] sync specified device",         nargs="+", metavar="MAC", type=mac_str)
    args_sync    .add_argument("--sync-all",            help="[root required] sync all paired devices",       action="store_true")
    args_sync    .add_argument("--pull",                help="[root required] import a Windows Classic link key into BlueZ", metavar="MAC", type=mac_str)
    args_backup  .add_argument("-n", "--no-backup",     help="process without backup",                        action="store_true")
    args_backup  .add_argument("--restore",             help="[root required] restore a backup, backing up the current Registry first",
                                                                                                              metavar="FILE")

    # NOTE:
    #   default=False sets opts.backup=False when option doesn't set by user
    #   when user set `--backup` without path opts.backup would be None
    #   when user set `--backup /path` opts.backup would be a /path
    args_backup  .add_argument("-b", "--backup",        help=f"path to backup directory, default: {DEFAULT_BACKUP_PATH}",
                                                                                                              nargs="?", metavar="path", default=False)
    # fmt: on
    return arg_parser


def _opt_backup(value):
    """
    Args:
        value(bool|str|None)
    Returns:
        bool|str|None:
            None: `--backup` doesn't apper on command line
            True: `--backup` given without path
            str:  `--backup /path` given
    """

    if value is False:
        # default= applied because --backup absent in command line
        return None

    if value is None:
        # --backup given without value  => means do backup
        return True

    return value


@contextmanager
def no_device_error_handler():
    try:
        yield
    except DeviceNotFoundError as err:
        message = err.args[0]
        raise Halt(message, "device_not_found", text=f"ERROR: {message}\nNothing changed.") from err


REGISTRY_ERROR_HINTS = """
Possible causes:
  - the Windows partition is mounted read-only: remount it read-write
  - Windows Fast Startup or hibernation is on, so Linux mounts the partition read-only:
    turn off Fast Startup in Windows and shut Windows down fully (not restart)

Run with DEBUG=1 to see the reged output and the traceback."""


@contextmanager
def invalid_backup_handler():
    """Report a file that can't be restored; the read-only and Fast Startup hints don't apply"""
    try:
        yield
    except InvalidBackupError as err:
        raise Halt(str(err), "invalid_backup", text=f"ERROR: {err}\nNothing changed.") from err


@contextmanager
def registry_error_handler():
    """Report RegistryError as a readable message; with DEBUG=1 keep the traceback"""
    try:
        yield
    except RegistryError as err:
        if is_debug():
            raise
        raise Halt(
            str(err), "registry", text=f"ERROR: {err}\nNothing changed.\n{REGISTRY_ERROR_HINTS}"
        ) from err


def make_reporter(opts):
    """
    Returns:
        TextReporter|JsonReporter: for `--json`, `--bot` or people
    """
    if opts.json:
        return JsonReporter(dry_run=opts.dry_run)
    return TextReporter(bot=opts.bot)


class Application:
    def __init__(self, opts, reporter=None):
        """
        Args:
            opts (argparse.Namespace)
            reporter (TextReporter|JsonReporter): [default: @see `make_reporter`]
        """
        self.opts = opts
        self.reporter = reporter if reporter is not None else make_reporter(opts)
        # fmt: off
        self.__windows_path         = None
        self.__windows_registry     = None
        self.__windows_key_store    = None
        self.__sync_manager         = None
        # fmt: on

    def _opts_win_mount_point(self):
        """
        Returns:
            str|None: non-empty --win ARG or None
        """
        mount_point = self.opts.win
        if mount_point is not None:
            mount_point = mount_point[0]

        if mount_point == "":
            mount_point = None

        return mount_point

    def _windows_path(self):
        """
        !cached

        Returns:
            (str): --win ARG or guessed Windows mount point
        """
        if self.__windows_path is None:
            if self._opts_win_mount_point() is not None:
                self.__windows_path = self._opts_win_mount_point()
            else:
                self.__windows_path = locate_windows_mount_points()[0]

        return self.__windows_path

    def _windows_registry(self):
        """
        !cached

        Returns:
            WindowsRegistry
        """
        require_univocal_windows_location(self._opts_win_mount_point())
        if self.__windows_registry is None:
            self.__windows_registry = WindowsRegistry(windows_path=self._windows_path())
        return self.__windows_registry

    def _windows_key_store(self):
        """
        !cached

        Returns:
            WindowsKeyStore
        """
        if self.__windows_key_store is None:
            self.__windows_key_store = WindowsKeyStore(self._windows_registry())
        return self.__windows_key_store

    def _sync_manager(self):
        """
        !cached

        Returns:
            BtSyncManager
        """
        if self.__sync_manager is None:
            linux_key_store = LinuxKeyStore()
            require_bt_dir_access(linux_key_store)
            self.__sync_manager = BtSyncManager(
                source=linux_key_store,
                target=self._windows_key_store(),
            )
        return self.__sync_manager

    def _backup_key_store(self):
        """
        Returns:
            KeyStore: the store to back up
                NOTE: a restore doesn't read Linux keys, so it doesn't need the BlueZ directory
        """
        if self.opts.restore is not None:
            return self._windows_key_store()
        return self._sync_manager().target

    def is_dry_run(self):
        return self.opts.dry_run is True

    def list_win_mounts(self):
        self.reporter.win_mounts(locate_windows_mount_points())

    def _needs_windows_location(self):
        """
        Returns:
            bool: whether the given options work on a single Windows location
                (`--list-win-mounts` alone doesn't: it lists all of them)
        """
        return (
            self.opts.list
            or self.opts.sync is not None
            or self.opts.sync_all
            or self.opts.pull is not None
            or self.opts.restore is not None
            or _opt_backup(self.opts.backup) is not None
        )

    def _writes_windows(self):
        """
        Returns:
            bool: whether the given options write to the Windows partition
        """
        is_write = self.opts.sync is not None or self.opts.sync_all or self.opts.restore is not None
        return is_write and not self.is_dry_run()

    def list_devices(self):
        sync_manager = self._sync_manager()
        self.reporter.devices_list(
            {
                "works": sync_manager.devices_both_synced(),
                "needs_sync": sync_manager.devices_needs_sync(),
                "missing_win": sync_manager.devices_absent_windows(),
                "missing_pairing_key": sync_manager.devices_without_pairingkey(),
            },
            qualify_macs=sync_manager.macs_with_several_units(),
        )

    def backup(self, path):
        """Backups Hive file to given or default path
        Args:
            path (str|bool):
                True  use DEFAULT_BACKUP_PATH
                str   use given path
        """
        backup_path = path
        if backup_path is True:
            backup_path = DEFAULT_BACKUP_PATH

        saved_filename, restore_filename = self._backup_key_store().backup(
            backup_path,
            dry_run=self.is_dry_run(),
            owned_dir=backup_path == DEFAULT_BACKUP_PATH,
        )
        restore_cmd = shlex.join(
            ["sudo", APP_NAME, "--restore", saved_filename, "--win", self._windows_path()]
        )
        self.reporter.backup(saved_filename, restore_filename, self.is_dry_run(), restore_cmd)

    def check_restore(self, backup_file_path):
        """Rejects a file that can't be restored, before anything is written"""
        with invalid_backup_handler():
            self._windows_key_store().check_backup(backup_file_path)

    def restore(self, backup_file_path):
        """Restores the hive from given backup

        Args:
            backup_file_path (str)
        """
        with invalid_backup_handler():
            target_filename = self._windows_key_store().restore(
                backup_file_path, dry_run=self.is_dry_run()
            )

        self.reporter.restored(backup_file_path, target_filename, self.is_dry_run())

    def sync_devices(self, macs):
        """Sync specified devices

        Args:
          macs (list<str>): list of devices MACs
        """
        with no_device_error_handler():
            pushed = self._sync_manager().push(macs, dry_run=self.is_dry_run())

        self.reporter.pushed(pushed, self.is_dry_run())
        self.reporter.sync_done(macs, self.is_dry_run())

    def pull_classic(self, mac):
        linux = LinuxKeyStore()
        require_bt_dir_access(linux)
        linux_adapters = {
            device.adapter_mac
            for device in linux.get_devices()
            if device.mac == mac and device.kind == BluetoothDevice.KIND_CLASSIC
        }
        try:
            self._windows_registry().require_clean_source()
            matches = [
                device
                for device in self._windows_key_store().get_devices()
                if device.mac == mac
                and device.kind == BluetoothDevice.KIND_CLASSIC
                and device.adapter_mac in linux_adapters
            ]
        except RegistryError as err:
            raise Halt(str(err), "registry") from err
        except (ConfigParserError, ValueError, OSError):
            raise Halt("Couldn't read the Windows Bluetooth pairing records.", "registry") from None

        if len(matches) != 1:
            raise Halt(
                f"Expected one matching Classic bond for {mac} on the same adapter in Windows and BlueZ.",
                "device_not_found",
            )

        dry_run = self.is_dry_run()
        if not dry_run:
            require_bluez_stopped()
        backup_path = _opt_backup(self.opts.backup)
        if not isinstance(backup_path, str):
            backup_path = DEFAULT_BACKUP_PATH
        try:
            target, backup, changed = linux.import_classic(matches[0], backup_path, dry_run=dry_run)
        except LinuxBondError as err:
            raise Halt(str(err), "bluez") from err
        except OSError:
            raise Halt(
                "Couldn't back up or update the BlueZ record. Check permissions and any reported backup.",
                "bluez",
            ) from None

        self.reporter.imported(matches[0], target, backup, changed, dry_run)

    def sync_all(self):
        sync_manager = self._sync_manager()
        with sync_manager.no_cache():
            devices_for_push = sync_manager.devices_needs_sync()

            if devices_for_push is None or len(devices_for_push) == 0:
                self.reporter.nothing_to_sync()
                return

            self.reporter.syncing(devices_for_push, qualify_macs=sync_manager.macs_with_several_units())

            with no_device_error_handler():
                pushed = sync_manager.push(devices_for_push, dry_run=self.is_dry_run())

            self.reporter.pushed(pushed, self.is_dry_run())
            self.reporter.sync_all_done(self.is_dry_run())

    def run(self):
        if self._needs_windows_location():
            require_univocal_windows_location(user_selected_location=self._opts_win_mount_point())
            self.reporter.windows_mount(self._windows_path())

        if self.opts.restore is not None:
            self.check_restore(self.opts.restore)

        if self.opts.pull is not None:
            self.pull_classic(self.opts.pull)
            return

        if self._writes_windows():
            # before the backup: a backup of a hive that can't be written is of no use
            require_writable_windows(self._windows_path())

        if self.opts.list_win_mounts:
            self.list_win_mounts()

        if self.opts.list:
            self.list_devices()

        opt_backup = _opt_backup(self.opts.backup)
        if opt_backup is None and self.opts.restore is not None:
            # a restore always backs up the current hive first
            opt_backup = True

        if opt_backup is not None:
            self.backup(opt_backup)

        if self.opts.restore is not None:
            self.restore(self.opts.restore)

        if self.opts.sync is not None:
            self.sync_devices(self.opts.sync)

        if self.opts.sync_all:
            self.sync_all()


def parse_argv():
    parser = _argv_parser()
    if len(sys.argv) == 1:
        parser.print_help()
        print()
        require_chntpw_package()
        return

    opts = parser.parse_args()

    if is_debug():
        print(f"argv: {opts}")

    if opts.version:
        print(f"{APP_NAME} {__version__}")
        return

    # fmt: off
    blank_states = {
        "list": False,
        "list_win_mounts": False,
        "sync_all": False,
        "sync": None,
        "restore": None,
        "pull": None,
    }
    # fmt: on

    opts_dict = vars(opts)

    required_specified = [name for name in blank_states if opts_dict[name] != blank_states[name]]

    if len(required_specified) == 0:
        parser.error("missing required argument")

    if opts.json and opts.bot:
        parser.error("`--json` can't be used alongside with `--bot`")

    if opts.sync_all is True and opts.sync is not None:
        parser.error("`--sync-all` can't be used alongside with `--sync MAC`")

    opt_backup = _opt_backup(opts.backup)

    if opts.no_backup is True and opt_backup is not None:
        parser.error("`--backup` can't be used alongside with `--no-backup`")

    is_sync = opts.sync_all is True or opts.sync is not None
    is_restore = opts.restore is not None
    is_pull = opts.pull is not None

    if is_pull and (is_sync or is_restore or opts.list or opts.list_win_mounts or opts.bot):
        parser.error("use --pull as a separate action; use --json for machine-readable output")
    if is_pull and opts.no_backup:
        parser.error("--pull always backs up the BlueZ record before changing it")
    if is_pull and is_debug():
        parser.error("unset DEBUG before using --pull to keep pairing keys out of diagnostic output")

    if is_restore and (is_sync or opts.list):
        parser.error("`--restore` can't be used alongside with `-l`, `--sync` or `--sync-all`")

    if is_restore and opts.no_backup is True:
        parser.error(
            "`--restore` always backs up the current Registry first: `--no-backup` can't be used"
        )

    is_backup_concern = opts.no_backup is True or opt_backup is not None

    if is_backup_concern and not (is_sync or is_restore or is_pull):
        parser.error("--backup/--no-backup requires --sync, --sync-all, --restore or --pull")

    if is_sync and not is_backup_concern:
        msg = f"""Neither backup option given!\n
    Windows Registry Hive file will be updated!
    chntpw/reged tool is non-official and hackish Hive file editing tool.
    It is recommended to do backup prior writing into Hive file.

    Use:
      -b [path], --backup [path]    [default: {DEFAULT_BACKUP_PATH}]
      -n, --no-backup               process without backup

    WARNING:
        Windows Registry Hive file may contain sensitive data. You shouldn't keep this file
        on a storage which may be accessed by others. Consider to remove backup files as soon
        as possible after ensure Windows boots and works correctly.
"""
        parser.error(msg)

    return opts


def main():
    require_linux()
    opts = parse_argv()

    if opts is None:
        return

    app = Application(opts)
    try:
        require_chntpw_package()
        with registry_error_handler():
            app.run()
    except Halt as halt:
        app.reporter.halt(halt)

    app.reporter.finish()
