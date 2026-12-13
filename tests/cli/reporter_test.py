"""Text and --bot rendering of command results"""

import json

import pytest

from bt_dualboot import __version__
from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.cli.reporter import JsonReporter, TextReporter
from bt_dualboot.cli.tools import Halt

ADAPTER = "A0:00:00:00:00:01"


def device(mac, name="Mouse", pairing_key="11" * 16, ltk=None):
    return BluetoothDevice(
        mac=mac, name=name, adapter_mac=ADAPTER, pairing_key=pairing_key, ltk=ltk, source="Linux"
    )


def test_dry_run_push_lists_a_mac_once(capsys):
    """a dual-mode device is two units, but one MAC"""
    mac = "D0:00:00:00:00:03"
    classic = device(mac)
    le = device(mac, pairing_key=None, ltk="22" * 16)

    TextReporter().pushed([classic, le, device("D0:00:00:00:00:04")], dry_run=True)

    assert capsys.readouterr().out == f"> DRY RUN: push devices {mac}, D0:00:00:00:00:04\n"


def test_push_prints_nothing_when_performed(capsys):
    TextReporter().pushed([device("D0:00:00:00:00:03")], dry_run=False)

    assert capsys.readouterr().out == ""


def test_bot_keeps_misspelled_section_id(capsys):
    groups = {
        "works": [],
        "needs_sync": [],
        "missing_win": [],
        "missing_pairing_key": [device("D0:00:00:00:00:05")],
    }

    TextReporter(bot=True).devices_list(groups, qualify_macs=set())

    assert capsys.readouterr().out == (
        "works NONE\nneeds_sync NONE\nmissing_win NONE\nmissing_paring_key D0:00:00:00:00:05 Mouse\n"
    )


def test_backup_restore_hint_only_when_performed(capsys):
    reporter = TextReporter()

    reporter.backup("/b/SYSTEM-1", "/w/SYSTEM", dry_run=True, restore_command="sudo x")
    reporter.backup("/b/SYSTEM-1", "/w/SYSTEM", dry_run=False, restore_command="sudo x")

    assert capsys.readouterr().out == (
        "> DRY RUN BACKUP /w/SYSTEM to /b/SYSTEM-1\n> BACKUP /w/SYSTEM to /b/SYSTEM-1\n  To restore: sudo x\n"
    )


def json_output(capsys):
    return json.loads(capsys.readouterr().out)


class TestJsonReporter:
    def test_minimal_document(self, capsys):
        JsonReporter(dry_run=False).finish()

        assert json_output(capsys) == {
            "schema": 1,
            "version": __version__,
            "dry_run": False,
            "windows_mount": None,
        }

    def test_keys_only_for_actions_that_ran(self, capsys):
        reporter = JsonReporter(dry_run=True)
        reporter.windows_mount("/mnt/win")
        reporter.backup("/b/SYSTEM-1", "/w/SYSTEM", dry_run=True, restore_command="sudo x")
        reporter.syncing([device("D0:00:00:00:00:03")], qualify_macs=set())
        reporter.pushed([device("D0:00:00:00:00:03")], dry_run=True)
        reporter.sync_all_done(dry_run=True)
        reporter.finish()

        document = json_output(capsys)
        assert document["dry_run"] is True
        assert document["windows_mount"] == "/mnt/win"
        assert document["backup"] == {"file": "/b/SYSTEM-1", "target": "/w/SYSTEM"}
        assert document["synced"] == [
            {
                "mac": "D0:00:00:00:00:03",
                "name": "Mouse",
                "adapter_mac": ADAPTER,
                "kind": "classic",
                "class": None,
            }
        ]
        assert "list" not in document
        assert "restored" not in document
        assert "error" not in document

    def test_dual_mode_device_is_two_entries(self, capsys):
        mac = "D0:00:00:00:00:03"
        reporter = JsonReporter(dry_run=False)
        reporter.pushed([device(mac), device(mac, pairing_key=None, ltk="22" * 16)], dry_run=False)
        reporter.finish()

        assert [(d["mac"], d["kind"]) for d in json_output(capsys)["synced"]] == [
            (mac, "classic"),
            (mac, "le"),
        ]

    def test_list_uses_correct_section_ids(self, capsys):
        mouse = BluetoothDevice(
            mac="D0:00:00:00:00:05", name="Mouse", adapter_mac=ADAPTER, device_class="0x002580"
        )
        groups = {"works": [], "needs_sync": [], "missing_win": [], "missing_pairing_key": [mouse]}

        reporter = JsonReporter(dry_run=False)
        reporter.devices_list(groups, qualify_macs=set())
        reporter.finish()

        assert json_output(capsys)["list"] == {
            "works": [],
            "needs_sync": [],
            "missing_win": [],
            "missing_pairing_key": [
                {
                    "mac": "D0:00:00:00:00:05",
                    "name": "Mouse",
                    "adapter_mac": ADAPTER,
                    "kind": None,
                    "class": "0x002580",
                }
            ],
        }

    def test_nothing_to_sync_is_empty_list(self, capsys):
        reporter = JsonReporter(dry_run=False)
        reporter.nothing_to_sync()
        reporter.finish()

        assert json_output(capsys)["synced"] == []

    def test_halt_prints_results_so_far_and_error(self, capsys):

        reporter = JsonReporter(dry_run=False)
        reporter.backup("/b/SYSTEM-1", "/w/SYSTEM", dry_run=False, restore_command="sudo x")

        with pytest.raises(SystemExit) as exc_info:
            reporter.halt(Halt("Couldn't write", "registry", text="ERROR: Couldn't write\nhints"))

        assert exc_info.value.code == 1
        document = json_output(capsys)
        assert document["backup"] == {"file": "/b/SYSTEM-1", "target": "/w/SYSTEM"}
        assert document["error"] == {"type": "registry", "message": "Couldn't write"}
