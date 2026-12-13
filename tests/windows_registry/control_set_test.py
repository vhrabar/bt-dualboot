"""#38: Windows boots from the ControlSet named by Select\\Current"""

from configparser import ConfigParser

from pytest import mark

from bt_dualboot.windows_registry import FALLBACK_CONTROL_SET

from .shared_fixtures import *


def set_current(windows_registry, dword):
    windows_registry.import_dict({"Select": {'"Current"': dword}})


def test_blank_hive_uses_controlset001(windows_registry):
    assert windows_registry.current_control_set() == "ControlSet001"


@mark.parametrize(
    "dword, expected",
    [
        ("dword:00000002", "ControlSet002"),
        ("dword:00000003", "ControlSet003"),
        ("dword:0000000a", "ControlSet010"),
    ],
)
def test_reads_select_current(windows_registry, dword, expected):
    set_current(windows_registry, dword)
    assert windows_registry.current_control_set() == expected


def test_invalid_current_falls_back_with_warning(windows_registry, capsys):
    set_current(windows_registry, "dword:00000000")

    assert windows_registry.current_control_set() == FALLBACK_CONTROL_SET
    assert (
        "Couldn't read the active ControlSet (Select\\Current=dword:00000000)" in capsys.readouterr().err
    )


def test_missing_select_falls_back_with_warning(windows_registry, monkeypatch, capsys):
    """reged exports a missing key as an empty file"""
    monkeypatch.setattr(windows_registry, "export_as_config", lambda reg_key: ConfigParser())

    assert windows_registry.current_control_set() == FALLBACK_CONTROL_SET
    assert "Select\\Current=None" in capsys.readouterr().err


def test_is_read_once(windows_registry, monkeypatch):
    windows_registry.current_control_set()
    monkeypatch.setattr(windows_registry, "export_as_config", None)

    assert windows_registry.current_control_set() == "ControlSet001"
