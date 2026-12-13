import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from operator import itemgetter

from pytest import fixture, mark

from bt_dualboot.cli.app import DEFAULT_BACKUP_PATH
from bt_dualboot.windows_registry import WINDOWS10_REGISTRY_PATH, WindowsRegistry
from tests.bt_windows.shared_fixtures import (
    # valid for --sync
    MAC_NEED_SYNC_1,
    MAC_NEED_SYNC_2,
    # not valid for --sync
    # MAC_NO_WIN_PAIR_2,
    UNKNOWN_MAC_1,
    UNKNOWN_MAC_2,
    import_devices,
    test_scheme,
)
from tests.helpers import pytest_unwrap
from tests_integration.helpers import (
    cli_result,
    debug_shell,
    snapshot_cli_result,
    sudo_cmp,
    sudo_exists,
    sudo_mode,
    sudo_unlink,
)

OPTS_WIN_MOUNT = ["--win", "/mnt/win"]
WIN_MOUNT_POINT = os.path.join(os.sep, "mnt", "win")
SYSTEM_REG = os.path.join(WIN_MOUNT_POINT, WINDOWS10_REGISTRY_PATH)
CLI_CONTEXT = "[env_single_windows] valid environment with single windows mounted"


def with_win(cmd_opts):
    return [*OPTS_WIN_MOUNT, *cmd_opts]


def filter_devices_macs(stdout, section_id):
    return [
        line.split(" ")[1] for line in stdout.split("\n") if line != "" and line.find(section_id) == 0
    ]


def snapshot_cli(*args, context=CLI_CONTEXT, **kwrd):
    return snapshot_cli_result(*args, context=context, **kwrd)


def snapshot_cli_win(snapshot, cmd_opts, *args, **kwrd):
    actual_opts = [*OPTS_WIN_MOUNT, *cmd_opts]
    return snapshot_cli(snapshot, actual_opts, *args, **kwrd)


@contextmanager
def assert_hive_backup_ok(tmpdir, target_backup_path, should_absent=False):
    """Assert Hive file backup ok

    Creates a copy of Hive file before changes for reference
    Provide FAKETIME= value for the yield
    yield
    Assert backup file match the reference or absent for dry-run
    Cleanup files

    Usage:
        with assert_hive_backup_ok(tmpdir, "/path/to/backup") as fake_time:
            snapshot_cli_result(..., fake_time=fake_time)
            ...

    Args:
        tmpdir (pathlib.Path): temporary dir for test/suite,
            kind of acquired by tmp_path_factory fixture
        target_backup_path (str): target path for Hive backup
        should_absent(bool): when True, asserted backup file doesn't exist
    """

    reg_reference_file_path = tmpdir / "SYSTEM-reference"
    shutil.copy(SYSTEM_REG, reg_reference_file_path)

    yield {"fake_time": "@2020-12-24 20:30:00"}

    backup_file_path = os.path.join(target_backup_path, "SYSTEM-2020-12-24--20-30-00")
    if should_absent is True:
        assert sudo_exists(backup_file_path) is False, "Hive backup should NOT exist"
    else:
        assert sudo_cmp(str(reg_reference_file_path), backup_file_path), (
            "Hive backup should equal to source"
        )
        assert sudo_mode(backup_file_path) == 0o600, "Hive backup should be private"
        assert sudo_mode(target_backup_path) == 0o700, "backup directory should be private"

        os.unlink(reg_reference_file_path)

        # this file were created with super user privileges
        sudo_unlink(backup_file_path)


@fixture(scope="module")
def tmpdir(tmp_path_factory):
    return tmp_path_factory.mktemp("cli_app__env_single_windows")


@fixture(scope="module")
def registry_file_path(tmpdir):
    backup_reg = str(tmpdir / "SYSTEM")
    shutil.copy(SYSTEM_REG, backup_reg)
    yield SYSTEM_REG
    shutil.move(backup_reg, SYSTEM_REG)


@fixture(scope="module")
def windows_registry(registry_file_path):
    return WindowsRegistry(registry_file_path)


@fixture(scope="module", autouse=True)
def import_windows_devices_once(windows_registry):
    do_import = pytest_unwrap(import_devices)
    scheme = pytest_unwrap(test_scheme)()

    do_import(windows_registry, scheme)


@mark.manual
def test_initial(debug_shell):
    """
    Spawn shell in context with having prepared Linux & Windows bluetooth configs
    invoke using:
        dev/start-tests-manual  (or: pytest -m manual)
    """
    with debug_shell():
        print("It's initial state with prepared Linux & Windows bluetooth configs")
        print(f"Command-line tip:\n  sudo ./bt-dualboot {' '.join(with_win([]))} ...")


def test_no_args(snapshot):
    """should be identical to -h"""

    for res in snapshot_cli(snapshot, []):
        retcode, stdout = itemgetter("retcode", "stdout")(res)
        assert stdout.find("-h, --help") > 0
        assert retcode == 0


def test_no_args_but_win(snapshot):
    """should be error"""

    for res in snapshot_cli(snapshot, with_win([])):
        assert res["retcode"] == 2


def test_help(snapshot):
    snapshot_cli(snapshot, ["-h"])


# --backup && --no-backup  => Error
def test_no_backup_and_backup(snapshot):
    """should fail with error about incompatibility --backup and --no-backup flags"""
    cmd_opts = ["-l", "--backup", "--no-backup"]
    for res in snapshot_cli_win(snapshot, cmd_opts, sudo=True):
        retcode, stderr = itemgetter("retcode", "stderr")(res)
        assert stderr.find("`--backup` can't be used alongside with `--no-backup`") > 0
        assert retcode == 2


def test_backup_without_sync(snapshot):
    """should fail with error about --backup shouldn't be used without --sync/--sync-all"""
    cmd_opts = ["-l", "--backup"]
    for res in snapshot_cli_win(snapshot, cmd_opts, sudo=True):
        retcode, stderr = itemgetter("retcode", "stderr")(res)
        assert (
            stderr.find(
                "--backup/--no-backup options makes sense only with --sync/--sync-all/--restore options"
            )
            > 0
        )
        assert retcode == 2


def test_no_backup_without_sync(snapshot):
    """should fail with error about --no-backup shouldn't be used without --sync/--sync-all"""
    cmd_opts = ["-l", "--no-backup"]
    for res in snapshot_cli_win(snapshot, cmd_opts, sudo=True):
        retcode, stderr = itemgetter("retcode", "stderr")(res)
        assert (
            stderr.find(
                "--backup/--no-backup options makes sense only with --sync/--sync-all/--restore options"
            )
            > 0
        )
        assert retcode == 2


# $ --list-win-mounts
def test_list_win_mounts(snapshot):
    """should list Windows locations and exit 0 even when none is auto-discovered"""
    for res in snapshot_cli(snapshot, ["--list-win-mounts"]):
        retcode, stdout = itemgetter("retcode", "stdout")(res)
        assert stdout.find("No Windows partitions found") > 0
        assert retcode == 0


# (user) $ -l
def test_list(snapshot):
    """should fail with error about permissions to /var/lib/bluetooth"""
    cmd_opts = ["-l"]
    for res in snapshot_cli_win(snapshot, cmd_opts):
        retcode, stderr = itemgetter("retcode", "stderr")(res)
        assert stderr.find("No Bluetooth devices found") > 0
        assert retcode == 1


# (root) # -l
def test_list_sudo(snapshot):
    """should list bluetooth devices"""
    cmd_opts = ["-l"]
    for res in snapshot_cli_win(snapshot, cmd_opts, sudo=True):
        retcode, stdout = itemgetter("retcode", "stdout")(res)
        assert stdout.find("Works both in Linux and Windows") > 0
        assert stdout.find("Needs sync") > 0
        assert stdout.find("Have to be paired in Windows") > 0
        assert retcode == 0


# (root) # -l --bot
def test_list_bot_sudo(snapshot):
    """should list bluetooth devices"""
    cmd_opts = ["-l", "--bot"]
    for res in snapshot_cli_win(snapshot, cmd_opts, sudo=True):
        assert res["retcode"] == 0


# (root) # python3 -m bt_dualboot -l --bot
def test_list_as_module_bot_sudo(snapshot):
    """should list bluetooth devices"""
    cmd_opts = ["-l", "--bot"]
    for res in snapshot_cli_win(
        snapshot, cmd_opts, sudo=True, launcher=["python3", "-m", "bt_dualboot"]
    ):
        assert res["retcode"] == 0


# (root) # -l == --list
def test_list_synonyms():
    headers = ["retcode", "stdout", "stderr"]
    # fmt: off
    res_l       = cli_result(with_win(["-l"]),        sudo=True)
    res_list    = cli_result(with_win(["--list"]),    sudo=True)
    # fmt: on

    assert res_list["retcode"] == 0, "retcode should be 0"

    for key in headers:
        assert res_l[key] == res_list[key], f"{headers[key]} expected to be the same"


class BaseTestSync:
    @fixture(autouse=True)
    def ensure_before_sync(self, tmpdir):
        backup_reg = str(tmpdir / "SYSTEM_before_TestSync")
        shutil.copy(SYSTEM_REG, backup_reg)

        self.assert_needs_sync_and_works(self.initial_needs_sync())

        yield
        shutil.move(backup_reg, SYSTEM_REG)

    @fixture
    def example_tmpdir(self, tmpdir, request):
        """
        Args:
            tmpdir (pathlib.Path): high-order fixture
            request (pytest fixture)
        Returns:
            pathlib.Path: temporary directory for given example
        """
        test_class = self.__class__.__name__
        test_method = request.function.__func__.__name__
        example_dir = tmpdir / test_class / test_method
        example_dir.mkdir(parents=True)
        return example_dir

    @fixture
    def suite_snapshot(self, snapshot):
        """Append class name to snapshot path"""
        default_dir = snapshot.snapshot_dir
        test_name = default_dir.parts[-1]
        test_class = self.__class__.__name__
        snapshot.snapshot_dir = default_dir.parent / test_class / test_name
        return snapshot

    # @override
    def assert_after(self, expected_needs_sync):
        self.assert_needs_sync_and_works(expected_needs_sync)

    def assert_nothing_changed(self):
        self.assert_needs_sync_and_works(self.initial_needs_sync())

    def assert_needs_sync_and_works(self, expected_needs_sync):
        res = cli_result(self.build_opts(["-l", "--bot"]), sudo=True)
        stdout = res["stdout"]
        # fmt: off
        assert set(expected_needs_sync) == set(filter_devices_macs(stdout, "needs_sync"))
        assert set(expected_needs_sync) - set(filter_devices_macs(stdout, "works")) == set(expected_needs_sync),\
            "expected works section doesn't include devices needs sync"
        # fmt: on

    # @override
    def is_dry_run(self):
        return False

    # @override
    def extra_opts(self):
        return []

    def build_opts(self, cmd_opts, unset_backup=False):
        """Append cmd_opts with required opts

        Args:
            cmd_opts (list): list of test's concern options
            unset_backup (bool): prevent appending --backup/--no-backup options
                when backup in concern of the test

        Returns:
            list: full list of cli options for valid invocation
        """
        opts = with_win([*cmd_opts, *self.extra_opts()])
        sync_opts   = set(["--sync", "--sync-all"])  # fmt: skip
        backup_opts = set(["-b", "--backup", "-n", "--no-backup"])

        backup_applicable = len(set(opts) & sync_opts) > 0
        backup_opts_given = len(set(opts) & backup_opts) > 0
        should_unset_backup = backup_opts_given or unset_backup

        if backup_applicable and should_unset_backup is not True:
            opts.append("--no-backup")

        return opts

    def initial_needs_sync(self):
        return [
            MAC_NEED_SYNC_1,
            MAC_NEED_SYNC_2,
        ]


class DryRunMixin:
    def is_dry_run(self):
        return True

    # @override
    def extra_opts(self):
        return ["--dry-run"]

    # @override
    def assert_after(self, expected_needs_sync):
        self.assert_nothing_changed()


class TestBackupSynonyms(BaseTestSync):
    def test_backup_synonyms(self):
        """-b should equal --backup"""
        headers = ["retcode", "stdout", "stderr"]

        # make all devices synced to provide idempotempt invocation next two calls
        cli_result(with_win(["--no-backup", "--sync-all"]), sudo=True)

        # fmt: off
        res_long  = cli_result(with_win(["--backup", "--sync-all"]),  sudo=True)
        res_short = cli_result(with_win(["-b",       "--sync-all"]),  sudo=True)
        # fmt: on

        assert res_long["retcode"] == 0, "retcode should be 0"

        for key in headers:
            assert res_long[key] == res_short[key], f"{key} expected to be the same"

    def test_no_backup_synonyms(self):
        """-n should equal --no-backup"""
        headers = ["retcode", "stdout", "stderr"]

        # make all devices synced to provide idempotempt invocation next two calls
        cli_result(with_win(["--no-backup", "--sync-all"]), sudo=True)

        # fmt: off
        res_long  = cli_result(with_win(["--no-backup", "--sync-all"]),  sudo=True)
        res_short = cli_result(with_win(["-n",          "--sync-all"]),  sudo=True)
        # fmt: on

        assert res_long["retcode"] == 0, "retcode should be 0"

        for key in headers:
            assert res_long[key] == res_short[key], f"{key} expected to be the same"


class TestSync(BaseTestSync):
    def assert_sync_output(self, stdout, macs):
        macs_text = ", ".join(macs)
        if self.is_dry_run():
            assert f"> DRY RUN: push devices {macs_text}" in stdout
            assert "successfully" not in stdout
        else:
            assert f"synced {macs_text} successfully" in stdout

    def test_require_backup(self, suite_snapshot):
        """should die with backup options suggestion"""
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2], unset_backup=True)
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = "Neither backup option given"
            assert stderr.find(expected_error) >= 0
            assert retcode == 2

        self.assert_nothing_changed()

    def test_backup(self, suite_snapshot, example_tmpdir):
        """should backup Hive file to specified path"""
        # subdir doesn't exist, backup method should create it
        target_backup_path = str(example_tmpdir / "subdir")
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2, "--backup", target_backup_path])

        with assert_hive_backup_ok(
            example_tmpdir, target_backup_path, should_absent=self.is_dry_run()
        ) as backup_context:
            fake_time = backup_context["fake_time"]
            for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=fake_time):
                retcode, stdout = itemgetter("retcode", "stdout")(res)
                self.assert_sync_output(stdout, [MAC_NEED_SYNC_2])
                assert retcode == 0

        self.assert_after([MAC_NEED_SYNC_1])

    def test_backup_default(self, suite_snapshot, example_tmpdir):
        """should backup Hive file to default backup path"""
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2, "--backup"])

        with assert_hive_backup_ok(
            example_tmpdir, DEFAULT_BACKUP_PATH, should_absent=self.is_dry_run()
        ) as backup_context:
            fake_time = backup_context["fake_time"]
            for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=fake_time):
                retcode, stdout = itemgetter("retcode", "stdout")(res)
                self.assert_sync_output(stdout, [MAC_NEED_SYNC_2])
                assert retcode == 0

        self.assert_after([MAC_NEED_SYNC_1])

    # --sync MAC    => After: One device to sync left
    def test_single_mac(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            self.assert_sync_output(stdout, [MAC_NEED_SYNC_2])
            assert retcode == 0

        self.assert_after([MAC_NEED_SYNC_1])

    # --sync MAC MAC    => After: No devices to sync
    def test_multipe_macs(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2, MAC_NEED_SYNC_1])

        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            self.assert_sync_output(stdout, [MAC_NEED_SYNC_2, MAC_NEED_SYNC_1])
            assert retcode == 0

        self.assert_after(["NONE"])

    def test__when_no_devices__sync_single(self, suite_snapshot):
        # sync all devices => No devices to sync left
        cli_result(with_win(["--sync-all", "--no-backup"]), sudo=True)

        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = f"Can't push {MAC_NEED_SYNC_2}! Not found or already in sync!"
            assert stderr.find(expected_error) >= 0
            assert retcode == 1

    # --sync WRONG_MAC              => Error
    def test_wrong_mac(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", UNKNOWN_MAC_1])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = f"Can't push {UNKNOWN_MAC_1}! Not found"
            assert stderr.find(expected_error) >= 0
            assert retcode == 1

        self.assert_nothing_changed()

    # --sync WRONG_MAC VALID_MAC    => Error
    def test_valid_and_wrong_mac(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2, UNKNOWN_MAC_2])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = f"Can't push {UNKNOWN_MAC_2}! Not found"
            assert stderr.find(expected_error) >= 0
            assert retcode == 1

        self.assert_nothing_changed()

    # --sync                        => Error
    def test_missing_mac(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = "error: argument --sync: expected at least one argument"
            assert stderr.find(expected_error) >= 0
            assert retcode == 2

        self.assert_nothing_changed()

    def test_wrong_separator(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", f"{MAC_NEED_SYNC_1},{MAC_NEED_SYNC_2}"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = "error: argument --sync: MAC address must have the format XX:XX:XX:XX:XX:XX"
            assert stderr.find(expected_error) >= 0
            assert retcode == 2

        self.assert_nothing_changed()

    def test_incomplete_mac(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", "ABC"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            assert res["retcode"] == 2
            assert "MAC address must have the format XX:XX:XX:XX:XX:XX" in res["stderr"]

        self.assert_nothing_changed()

    def test_case_insensive(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync", MAC_NEED_SYNC_2.lower(), MAC_NEED_SYNC_1.lower()])

        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            self.assert_sync_output(stdout, [MAC_NEED_SYNC_2, MAC_NEED_SYNC_1])
            assert retcode == 0

        self.assert_after(["NONE"])


class TestSyncDryRun(DryRunMixin, TestSync):
    pass


class TestSyncAll(BaseTestSync):
    def assert_all_synced(self, res):
        retcode, stdout = itemgetter("retcode", "stdout")(res)
        assert stdout.find(MAC_NEED_SYNC_2) >= 0
        assert stdout.find(MAC_NEED_SYNC_1) >= 0
        assert stdout.find("done") >= 0
        assert retcode == 0
        self.assert_after(["NONE"])

    def test_require_backup(self, suite_snapshot):
        """should die with backup options suggestion"""
        cmd_opts = self.build_opts(["--sync-all"], unset_backup=True)
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            expected_error = "Neither backup option given"
            assert stderr.find(expected_error) >= 0
            assert retcode == 2

        self.assert_nothing_changed()

    def test_backup(self, suite_snapshot, example_tmpdir):
        """should backup Hive file to specified path"""
        # subdir doesn't exist, backup method should create it
        target_backup_path = str(example_tmpdir / "subdir")
        cmd_opts = self.build_opts(["--sync-all", "--backup", target_backup_path])

        with assert_hive_backup_ok(
            example_tmpdir, target_backup_path, should_absent=self.is_dry_run()
        ) as backup_context:
            fake_time = backup_context["fake_time"]
            for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=fake_time):
                self.assert_all_synced(res)

    def test_backup_default(self, suite_snapshot, tmpdir):
        """should backup Hive file to default backup path"""
        cmd_opts = self.build_opts(["--sync-all", "--backup"])

        with assert_hive_backup_ok(
            tmpdir, DEFAULT_BACKUP_PATH, should_absent=self.is_dry_run()
        ) as backup_context:
            fake_time = backup_context["fake_time"]
            for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=fake_time):
                self.assert_all_synced(res)

    # --sync-all    => After: No devices to sync
    def test_sync_all(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync-all"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            assert stdout.find(MAC_NEED_SYNC_2) >= 0
            assert stdout.find(MAC_NEED_SYNC_1) >= 0
            assert stdout.find("done") >= 0
            assert retcode == 0

        self.assert_after(["NONE"])

    # --sync-all --bot    => After: No devices to sync
    def test_sync_all_bot(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync-all", "--bot"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            assert stdout.find(MAC_NEED_SYNC_2) >= 0
            assert stdout.find(MAC_NEED_SYNC_1) >= 0
            assert stdout.find("done") >= 0
            assert retcode == 0

        self.assert_after(["NONE"])

    # --sync-all    => After: No devices to sync
    def test__when_no_devices__sync_all(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync-all"])

        # sync all devices => No devices to sync left
        cli_result(cmd_opts, sudo=True)

        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            assert res["retcode"] == 0

        self.assert_after(["NONE"])

    # --sync-all --sync MAC     => Error
    def test_sync_all_and_sync(self, suite_snapshot):
        cmd_opts = self.build_opts(["--sync-all", "--sync", MAC_NEED_SYNC_1])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            assert res["retcode"] == 2

        self.assert_nothing_changed()


class TestSyncAllDryRun(DryRunMixin, TestSyncAll):
    pass


class TestRestore(BaseTestSync):
    """--restore puts a backup back, and rejects a file that isn't one"""

    FAKE_TIME = "@2020-12-24 20:30:00"
    BACKUP_NAME = "SYSTEM-2020-12-24--20-30-00"

    def hive_bytes(self):
        with open(SYSTEM_REG, "rb") as f:
            return f.read()

    def sync_all_with_backup(self, backup_dir):
        """--sync-all -b backup_dir, returns the backup file"""
        res = cli_result(
            self.build_opts(["--sync-all", "--backup", backup_dir]), sudo=True, fake_time=self.FAKE_TIME
        )
        assert res["retcode"] == 0, res["stderr"]
        self.assert_after(["NONE"])
        return os.path.join(backup_dir, self.BACKUP_NAME)

    def test_restore(self, suite_snapshot, example_tmpdir):
        """after a sync, --restore of its backup gives back the hive byte for byte"""
        backup_file = self.sync_all_with_backup(str(example_tmpdir / "sync"))
        restore_backup_dir = str(example_tmpdir / "restore")

        cmd_opts = self.build_opts(["--restore", backup_file, "--backup", restore_backup_dir])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=self.FAKE_TIME):
            retcode, stdout = itemgetter("retcode", "stdout")(res)
            assert f"> RESTORE {backup_file} to {SYSTEM_REG}" in stdout
            assert retcode == 0

        assert sudo_cmp(backup_file, SYSTEM_REG), "hive should equal the backup"
        self.assert_nothing_changed()

        # the hive before the restore (synced) is backed up first
        restore_backup = os.path.join(restore_backup_dir, self.BACKUP_NAME)
        assert sudo_mode(restore_backup) == 0o600
        assert not sudo_cmp(backup_file, restore_backup), "the synced hive is backed up, not the old one"

        sudo_unlink(backup_file)
        sudo_unlink(restore_backup)

    def test_dry_run(self, suite_snapshot, example_tmpdir):
        backup_file = self.sync_all_with_backup(str(example_tmpdir / "sync"))
        before = self.hive_bytes()

        cmd_opts = self.build_opts(["--restore", backup_file, "--dry-run"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=self.FAKE_TIME):
            assert f"> DRY RUN RESTORE {backup_file} to {SYSTEM_REG}" in res["stdout"]
            assert res["retcode"] == 0

        assert self.hive_bytes() == before, "hive must stay unchanged"
        sudo_unlink(backup_file)

    def assert_rejected(self, snapshot, example_tmpdir, bad_file, message):
        """nothing changes and nothing is backed up"""
        backup_dir = str(example_tmpdir / "backup")
        before = self.hive_bytes()

        cmd_opts = self.build_opts(["--restore", bad_file, "--backup", backup_dir])
        for res in snapshot_cli(snapshot, cmd_opts, sudo=True):
            retcode, stdout, stderr = itemgetter("retcode", "stdout", "stderr")(res)
            assert message in stderr
            assert "Nothing changed." in stderr
            assert "Fast Startup" not in stderr
            assert "BACKUP" not in stdout
            assert retcode == 1

        assert self.hive_bytes() == before, "hive must stay unchanged"
        assert sudo_exists(backup_dir) is False, "no backup should be made"

    def test_not_a_hive(self, suite_snapshot, example_tmpdir):
        bad_file = str(example_tmpdir / "hostname")
        shutil.copy("/etc/hostname", bad_file)

        self.assert_rejected(suite_snapshot, example_tmpdir, bad_file, "isn't a Windows registry hive.")

    def test_truncated_hive(self, suite_snapshot, example_tmpdir):
        bad_file = str(example_tmpdir / "SYSTEM-truncated")
        with open(bad_file, "wb") as f:
            f.write(self.hive_bytes()[:4096])

        self.assert_rejected(
            suite_snapshot, example_tmpdir, bad_file, "has 4096 bytes, but the Windows registry"
        )


class TestJson(BaseTestSync):
    """every command prints one JSON document"""

    FAKE_TIME = "@2020-12-24 20:30:00"

    def json_cli(self, suite_snapshot, cmd_opts, dry_run=False, **kwrd):
        """Runs the command with --json, snapshots it, returns the parsed document"""
        opts = [*cmd_opts, "--json", *(["--dry-run"] if dry_run else [])]
        for res in snapshot_cli(suite_snapshot, self.build_opts(opts), sudo=True, **kwrd):
            document = json.loads(res["stdout"])
            assert document["schema"] == 1
            assert document["dry_run"] is dry_run
            assert res["stderr"] == ""
            self.retcode = res["retcode"]
        return document

    def test_list(self, suite_snapshot):
        document = self.json_cli(suite_snapshot, ["-l"])

        assert self.retcode == 0
        assert document["windows_mount"] == WIN_MOUNT_POINT
        assert set(document["list"]) == {"works", "needs_sync", "missing_win", "missing_pairing_key"}
        assert {d["mac"] for d in document["list"]["needs_sync"]} == {MAC_NEED_SYNC_1, MAC_NEED_SYNC_2}

    def test_list_win_mounts(self, suite_snapshot):
        document = self.json_cli(suite_snapshot, ["--list-win-mounts"])

        # the bind-mounted /mnt/win isn't auto-discovered, kind of test_list_win_mounts
        assert document["win_mounts"] == []
        assert document["windows_mount"] is None, "listing mounts doesn't use one"

    @mark.parametrize("dry_run", [False, True], ids=["write", "dry_run"])
    def test_sync(self, snapshot, dry_run):
        document = self.json_cli(
            self.named_snapshot(snapshot, "test_sync", dry_run), ["--sync", MAC_NEED_SYNC_1], dry_run
        )

        assert self.retcode == 0
        assert [d["mac"] for d in document["synced"]] == [MAC_NEED_SYNC_1]
        if dry_run:
            self.assert_nothing_changed()
        else:
            self.assert_after([MAC_NEED_SYNC_2])

    @mark.parametrize("dry_run", [False, True], ids=["write", "dry_run"])
    def test_sync_all_backup(self, snapshot, tmpdir, dry_run):
        backup_dir = str(tmpdir / f"TestJson-sync-all-{dry_run}")
        document = self.json_cli(
            self.named_snapshot(snapshot, "test_sync_all_backup", dry_run),
            ["--sync-all", "--backup", backup_dir],
            dry_run,
            fake_time=self.FAKE_TIME,
        )

        backup_file = os.path.join(backup_dir, "SYSTEM-2020-12-24--20-30-00")
        assert self.retcode == 0
        assert document["backup"] == {"file": backup_file, "target": SYSTEM_REG}
        assert {d["mac"] for d in document["synced"]} == {MAC_NEED_SYNC_1, MAC_NEED_SYNC_2}
        if dry_run:
            self.assert_nothing_changed()
        else:
            self.assert_after(["NONE"])
            sudo_unlink(backup_file)

    @mark.parametrize("dry_run", [False, True], ids=["write", "dry_run"])
    def test_restore(self, snapshot, tmpdir, dry_run):
        sync_dir = str(tmpdir / f"TestJson-restore-sync-{dry_run}")
        res = cli_result(
            self.build_opts(["--sync-all", "--backup", sync_dir]), sudo=True, fake_time=self.FAKE_TIME
        )
        assert res["retcode"] == 0, res["stderr"]
        backup_file = os.path.join(sync_dir, "SYSTEM-2020-12-24--20-30-00")
        restore_dir = str(tmpdir / f"TestJson-restore-{dry_run}")

        document = self.json_cli(
            self.named_snapshot(snapshot, "test_restore", dry_run),
            ["--restore", backup_file, "--backup", restore_dir],
            dry_run,
            fake_time=self.FAKE_TIME,
        )

        assert self.retcode == 0
        assert document["restored"] == {"file": backup_file, "target": SYSTEM_REG}
        assert document["backup"]["target"] == SYSTEM_REG
        if dry_run:
            self.assert_after(["NONE"])
        else:
            self.assert_nothing_changed()
            sudo_unlink(document["backup"]["file"])
        sudo_unlink(backup_file)

    def test_unknown_device(self, suite_snapshot):
        document = self.json_cli(suite_snapshot, ["--sync", UNKNOWN_MAC_1])

        assert self.retcode == 1
        assert document["error"]["type"] == "device_not_found"
        assert UNKNOWN_MAC_1 in document["error"]["message"]
        assert "synced" not in document
        self.assert_nothing_changed()

    def named_snapshot(self, snapshot, test_name, dry_run):
        """Snapshot directory TestJson/<test>_<write|dry_run>, kind of the other suites"""
        snapshot.snapshot_dir = (
            snapshot.snapshot_dir.parent.parent
            / self.__class__.__name__
            / f"{test_name}_{'dry_run' if dry_run else 'write'}"
        )
        return snapshot


READONLY_WIN_MOUNT_POINT = os.path.join(os.sep, "mnt", "win-ro")
# the same directory, read-write through the /src bind
READONLY_WIN_SOURCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "win_readonly")


@mark.skipif(
    not os.path.ismount(READONLY_WIN_MOUNT_POINT),
    reason="needs the read-only /mnt/win-ro bind from opts-Dockerfile",
)
class TestReadOnlyHive:
    """a read-only Windows partition (read-only mount, Fast Startup, hibernation)"""

    @fixture(autouse=True)
    def readonly_hive(self):
        """Copy the prepared hive (devices imported) to where /mnt/win-ro shows it read-only"""
        hive = os.path.join(READONLY_WIN_SOURCE, WINDOWS10_REGISTRY_PATH)
        os.makedirs(os.path.dirname(hive), exist_ok=True)
        shutil.copy(SYSTEM_REG, hive)
        yield hive
        shutil.rmtree(os.path.join(READONLY_WIN_SOURCE, "Windows"))

    @fixture
    def suite_snapshot(self, snapshot):
        """Append class name to snapshot path"""
        default_dir = snapshot.snapshot_dir
        snapshot.snapshot_dir = default_dir.parent / self.__class__.__name__ / default_dir.parts[-1]
        return snapshot

    def opts(self, cmd_opts):
        return ["--win", READONLY_WIN_MOUNT_POINT, *cmd_opts]

    def test_list(self):
        """reading still works"""
        res = cli_result(self.opts(["-l", "--bot"]), sudo=True)
        assert res["retcode"] == 0
        assert set(filter_devices_macs(res["stdout"], "needs_sync")) == {
            MAC_NEED_SYNC_1,
            MAC_NEED_SYNC_2,
        }

    def test_sync(self, suite_snapshot, readonly_hive):
        """should fail without a traceback, say nothing changed and leave the hive untouched"""
        with open(readonly_hive, "rb") as f:
            before = f.read()

        cmd_opts = self.opts(["--sync", MAC_NEED_SYNC_2, "--no-backup"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True):
            retcode, stdout, stderr = itemgetter("retcode", "stdout", "stderr")(res)
            assert "Traceback" not in stderr
            assert "is mounted read-only." in stderr
            assert "Nothing changed." in stderr
            assert "sudo mount -o remount,rw /mnt/win-ro" in stderr
            assert "Fast Startup" in stderr
            assert "successfully" not in stdout
            assert retcode == 1

        with open(readonly_hive, "rb") as f:
            assert f.read() == before, "hive must stay unchanged"

    def test_sync_all_backup(self, suite_snapshot, readonly_hive):
        """#37: stops before the backup, so no useless backup is left behind"""
        fake_time = "@2020-12-24 20:30:00"
        backup_file_path = os.path.join(DEFAULT_BACKUP_PATH, "SYSTEM-2020-12-24--20-30-00")
        assert sudo_exists(backup_file_path) is False, "precondition: no backup from other tests"

        cmd_opts = self.opts(["--sync-all", "--backup"])
        for res in snapshot_cli(suite_snapshot, cmd_opts, sudo=True, fake_time=fake_time):
            retcode, stdout, stderr = itemgetter("retcode", "stdout", "stderr")(res)
            assert "is mounted read-only." in stderr
            assert "BACKUP" not in stdout
            assert retcode == 1

        assert sudo_exists(backup_file_path) is False, "no backup should be made"

    def test_restore(self, readonly_hive, tmpdir):
        """#44: a restore is refused like a sync, before its backup"""
        backup_file = str(tmpdir / "SYSTEM-readonly-restore")
        shutil.copy(readonly_hive, backup_file)
        backup_dir = str(tmpdir / "readonly-restore-backup")

        res = cli_result(self.opts(["--restore", backup_file, "--backup", backup_dir]), sudo=True)
        assert "is mounted read-only." in res["stderr"]
        assert "BACKUP" not in res["stdout"]
        assert res["retcode"] == 1
        assert sudo_exists(backup_dir) is False, "no backup should be made"
        os.unlink(backup_file)

    def test_sync_all_dry_run(self):
        """#37: a dry run writes nothing, so it works on a read-only mount"""
        res = cli_result(self.opts(["--sync-all", "--no-backup", "--dry-run"]), sudo=True)
        assert res["retcode"] == 0
        assert "> DRY RUN: push devices" in res["stdout"]


class TestHibernatedWindows:
    """#37: Windows hibernated, or shut down with Fast Startup, on a read-write mount"""

    @fixture(autouse=True)
    def hiberfil(self, registry_file_path):
        """Fast Startup leaves hiberfil.sys starting with HIBR"""
        path = os.path.join(WIN_MOUNT_POINT, "hiberfil.sys")
        # the partition root belongs to root
        subprocess.run(["sudo", "sh", "-c", f"printf HIBR > {path}"], check=True)
        yield path
        sudo_unlink(path)

    @fixture
    def suite_snapshot(self, snapshot):
        """Append class name to snapshot path"""
        default_dir = snapshot.snapshot_dir
        snapshot.snapshot_dir = default_dir.parent / self.__class__.__name__ / default_dir.parts[-1]
        return snapshot

    def test_sync_all(self, suite_snapshot):
        with open(SYSTEM_REG, "rb") as f:
            before = f.read()

        for res in snapshot_cli(suite_snapshot, with_win(["--sync-all", "--no-backup"]), sudo=True):
            retcode, stderr = itemgetter("retcode", "stderr")(res)
            assert "Windows is hibernated on /mnt/win" in stderr
            assert "Nothing changed." in stderr
            assert "Turn off Fast Startup" in stderr
            assert retcode == 1

        with open(SYSTEM_REG, "rb") as f:
            assert f.read() == before, "hive must stay unchanged"

    def test_list(self):
        """reading still works"""
        res = cli_result(with_win(["-l", "--bot"]), sudo=True)
        assert res["retcode"] == 0
