"""Serialization of BluetoothDevice keys into Windows registry import data"""

import struct

from bt_dualboot.windows_registry import RegistryError

from .convert import hex_string_to_reg_hex_b, hex_string_to_reg_value, mac_to_reg_key
from .devices import REG_KEY__BLUETOOTH_PAIRING_KEYS


def reg_section_key(device):
    """Registry section holding the keys of given device

    Args:
        device (BluetoothDevice)

    Returns:
        str: classic devices: kind of 'ControlSet001\\...\\Keys\\a46b6c9de2fb' (shared by the adapter's devices)
            BLE devices: kind of 'ControlSet001\\...\\Keys\\a46b6c9de2fb\\e15a7c3b9d01'

    Raises:
        RegistryError: when the device has neither pairing key nor long term key
    """
    adapter_section_key = REG_KEY__BLUETOOTH_PAIRING_KEYS + "\\" + mac_to_reg_key(device.adapter_mac)
    if device.pairing_key:
        return adapter_section_key
    if device.ltk:
        return adapter_section_key + "\\" + mac_to_reg_key(device.mac)
    raise RegistryError(f"Missing pairing key or long term key for {device.adapter_mac}/{device.mac}")


def rand_to_erand(rand):
    """
    Args:
        rand (int): BlueZ `Rand`

    Returns:
        str: .reg hex(b) value: 64 bit, 8 bytes in little endian
    """
    hex_string = struct.pack("<Q", rand).hex().upper()
    return hex_string_to_reg_hex_b(hex_string)


def ediv_to_dword(ediv):
    """
    Args:
        ediv (int): BlueZ `EDiv`

    Returns:
        str: .reg dword value
            NOTE: the text represents the numeric hexadecimal value, not the
            little-endian byte sequence used to store REG_DWORD in the hive.
    """
    dword_val = struct.pack(">I", ediv).hex()
    return f"dword:{dword_val}"


def for_win_import(device):
    """Registry section and values for given device

    Args:
        device (BluetoothDevice)

    Returns:
        (str, dict): section key, values kind of { '"a4bfc6d0e5ff"': 'hex:...' }

    Raises:
        RegistryError: when the device has neither pairing key nor long term key
    """
    if device.pairing_key:
        device_key = f'"{mac_to_reg_key(device.mac)}"'
        pairing_key = hex_string_to_reg_value(device.pairing_key)
        return reg_section_key(device), {device_key: pairing_key}
    elif device.ltk:
        return reg_section_key(device), {
            '"LTK"': hex_string_to_reg_value(device.ltk),
            '"ERand"': rand_to_erand(device.rand),
            '"EDIV"': ediv_to_dword(device.ediv),
        }
    raise RegistryError(f"Device {device.mac} has neither pairing key, nor long term key")


def devices_to_import_dict(devices):
    """Registry import data for given devices

    Classic devices of one adapter share a registry section: their values are merged,
    so each device is written instead of overwriting the previous one (#25).

    Args:
        devices (list<BluetoothDevice>)

    Returns:
        dict: kind of { section_key: { value_name: value, ... }, ... } for `WindowsRegistry.import_dict`
    """
    for_import = {}
    for device in devices:
        sec_key, values = for_win_import(device)
        for_import.setdefault(sec_key, {}).update(values)
    return for_import
