from pytest import raises

from bt_dualboot.bluetooth_device import BluetoothDevice
from bt_dualboot.bt_windows.serialize import (
    devices_to_import_dict,
    ediv_to_dword,
    for_win_import,
    rand_to_erand,
    reg_section_key,
)
from bt_dualboot.windows_registry import RegistryError

ADAPTER_MAC = "A4:6B:6C:9D:E2:FB"
KEYS = r"ControlSet001\Services\BTHPORT\Parameters\Keys"


def classic(mac="A4:BF:C6:D0:E5:FF", pairing_key="A515CBE4E8F2E236FF999C0A53369EF6"):
    return BluetoothDevice(mac=mac, adapter_mac=ADAPTER_MAC, pairing_key=pairing_key)


def ble(mac="E1:5A:7C:3B:9D:01", rand=9862138215374452257, ediv=41253):
    return BluetoothDevice(
        mac=mac, adapter_mac=ADAPTER_MAC, ltk="E15A7C3B9D01E15A7C3B9D01E15A7C3B", rand=rand, ediv=ediv
    )


class Test__reg_section_key:
    def test_classic_uses_adapter_section(self):
        assert reg_section_key(classic(), KEYS) == KEYS + r"\a46b6c9de2fb"

    def test_ble_uses_device_subsection(self):
        assert reg_section_key(ble(), KEYS) == KEYS + r"\a46b6c9de2fb\e15a7c3b9d01"

    def test_no_keys_raises_registry_error(self):
        with raises(RegistryError, match="Missing pairing key or long term key"):
            reg_section_key(BluetoothDevice(mac="E3:5A:7C:3B:9D:03", adapter_mac=ADAPTER_MAC), KEYS)


class Test__rand_ediv:
    def test_rand_to_erand_is_little_endian_qword(self):
        assert rand_to_erand(9862138215374452257) == "hex(b):21,f6,32,7d,74,5a,dd,88"

    def test_rand_to_erand_zero(self):
        """#26: Rand=0 is valid for LE Secure Connections"""
        assert rand_to_erand(0) == "hex(b):00,00,00,00,00,00,00,00"

    def test_ediv_to_dword_is_numeric_hex(self):
        assert ediv_to_dword(41253) == "dword:0000a125"

    def test_ediv_to_dword_zero(self):
        assert ediv_to_dword(0) == "dword:00000000"


class Test__for_win_import:
    def test_classic(self):
        assert for_win_import(classic(), KEYS) == (
            KEYS + r"\a46b6c9de2fb",
            {'"a4bfc6d0e5ff"': "hex:a5,15,cb,e4,e8,f2,e2,36,ff,99,9c,0a,53,36,9e,f6"},
        )

    def test_ble(self):
        assert for_win_import(ble(), KEYS) == (
            KEYS + r"\a46b6c9de2fb\e15a7c3b9d01",
            {
                '"LTK"': "hex:e1,5a,7c,3b,9d,01,e1,5a,7c,3b,9d,01,e1,5a,7c,3b",
                '"ERand"': "hex(b):21,f6,32,7d,74,5a,dd,88",
                '"EDIV"': "dword:0000a125",
            },
        )

    def test_no_keys_raises_registry_error(self):
        """building registry keys for a device without keys raises RegistryError"""
        device = BluetoothDevice(mac="E3:5A:7C:3B:9D:03", adapter_mac=ADAPTER_MAC)
        with raises(RegistryError, match="neither pairing key, nor long term key"):
            for_win_import(device, KEYS)


class Test__devices_to_import_dict:
    def test_merges_classic_devices_of_one_adapter(self):
        """#25: devices sharing an adapter section must not overwrite each other"""
        for_import = devices_to_import_dict(
            [classic(), classic(mac="C2:9E:1D:E2:3D:A5", pairing_key="00" * 16)], KEYS
        )

        assert list(for_import) == [KEYS + r"\a46b6c9de2fb"]
        assert sorted(for_import[KEYS + r"\a46b6c9de2fb"]) == ['"a4bfc6d0e5ff"', '"c29e1de23da5"']

    def test_ble_devices_get_own_sections(self):
        for_import = devices_to_import_dict(
            [classic(), ble(), ble(mac="E2:5A:7C:3B:9D:02", rand=0, ediv=0)], KEYS
        )

        assert sorted(for_import) == [
            KEYS + r"\a46b6c9de2fb",
            KEYS + r"\a46b6c9de2fb\e15a7c3b9d01",
            KEYS + r"\a46b6c9de2fb\e25a7c3b9d02",
        ]

    def test_empty(self):
        assert devices_to_import_dict([], KEYS) == {}
