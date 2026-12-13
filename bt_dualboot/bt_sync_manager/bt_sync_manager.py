import sys
from contextlib import contextmanager

from bt_dualboot.bluetooth_device import BluetoothDevice


class DeviceNotFoundError(Exception):
    pass


class BtSyncManager:
    """Provides service for syncing of bluetooth pairing keys from a source to a target key store

    The CLI syncs Linux (source) to Windows (target).

    Devices are matched per sync unit: (adapter MAC, device MAC, key kind). A pairing key belongs
    to one adapter and one device, and Windows stores the classic and LE keys of a dual-mode
    device apart, so each unit is synced on its own.

    Terms:
        push: write pairing keys from source to target
        pull: write pairing keys from target to source (not implemented, out of scope of this tool)
    """

    def __init__(self, source, target):
        """
        Args:
            source (KeyStore): store the keys are read from, kind of LinuxKeyStore
            target (KeyStore): store the keys are written to, kind of WindowsKeyStore
        """
        self.source = source
        self.target = target
        self.index_cache = None

    def flush_cache(self):
        self.index_cache = None

    @contextmanager
    def no_cache(self):
        """
        Usage:
            with sync_manager.no_cache():
                pass
        """
        self.flush_cache()
        yield
        self.flush_cache()

    def _index_devices(self):
        """
        Indexes and chache BluetoothDevice lists both from source and target

        !cached

        NOTE: this index used to match source and target devices prior copy&update data

        Returns:
            dict<tuple:dict>:
                key: unit key (adapter_mac, device_mac, kind), @see `BluetoothDevice.unit_key`
                value: {"source": BluetoothDevice|None, "target": BluetoothDevice|None}
                    in source order, then units found in the target only
        """
        if self.index_cache is not None:
            return self.index_cache

        index = {}
        for role, store in (("source", self.source), ("target", self.target)):
            for device in store.get_devices():
                unit = index.setdefault(device.unit_key(), {"source": None, "target": None})
                if unit[role] is not None:
                    adapter_mac, mac, kind = device.unit_key()
                    print(
                        f"WARNING: {store.name} lists {mac} ({kind}) on adapter {adapter_mac} twice, "
                        "using the first",
                        file=sys.stderr,
                    )
                    continue
                unit[role] = device

        self.index_cache = index
        return self.index_cache

    def _source_units(self, with_target):
        """
        Args:
            with_target (bool): units the target has too, or units only the source has

        Returns:
            list<dict>: index values with a source device
        """
        return [
            unit
            for unit in self._index_devices().values()
            if unit["source"] is not None and (unit["target"] is not None) == with_target
        ]

    def devices_both_synced(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which have the same pairing_key in source and target
        """
        return [
            unit["source"]
            for unit in self._source_units(with_target=True)
            if unit["source"].synced(unit["target"])
        ]

    def _units_needing_sync(self):
        return [
            unit
            for unit in self._source_units(with_target=True)
            if not unit["source"].synced(unit["target"])
        ]

    def devices_needs_sync(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which exist both in source and target, but have different pairing keys
        """
        return [unit["source"] for unit in self._units_needing_sync()]

    def devices_absent_windows(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which only exist in source and have a pairing key or a long term key
                NOTE: a device paired to another adapter in target is absent for this adapter
        """
        return [
            unit["source"]
            for unit in self._source_units(with_target=False)
            if unit["source"].has_any_key()
        ]

    def devices_without_pairingkey(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which only exist in source but have neither a pairing key nor a long term key
        """
        return [
            unit["source"]
            for unit in self._source_units(with_target=False)
            if not unit["source"].has_any_key()
        ]

    def macs_with_several_units(self):
        """
        !uses cached

        Returns:
            set<str>: MACs of source devices paired to several adapters, or dual-mode:
                listing them needs the adapter and the key kind to tell the units apart
        """
        seen = set()
        several = set()
        for (_adapter_mac, mac, _kind), unit in self._index_devices().items():
            if unit["source"] is None:
                continue
            if mac in seen:
                several.add(mac)
            seen.add(mac)
        return several

    def _units_for_push(self, device_or_mac_or_list):
        """Resolves the push argument into sync units that need syncing

        A device with an adapter and a key kind, kind of the result of `devices_needs_sync`,
        is one unit. A MAC, or a device with only a MAC, stands for every unit of that MAC
        that needs syncing: all its adapters and key kinds.

        Args:
            device_or_mac_or_list (str|BluetoothDevice|list<str>|list<BluetoothDevice>)

        Returns:
            list<dict>: index values, in argument order, without duplicates

        Raises:
            DeviceNotFoundError: when an item has no unit that needs syncing
        """
        items = device_or_mac_or_list
        if not isinstance(items, list):
            items = [items]

        needs_sync = {unit["source"].unit_key(): unit for unit in self._units_needing_sync()}

        units = {}
        missing = []
        for item in items:
            if (
                isinstance(item, BluetoothDevice)
                and item.adapter_mac is not None
                and item.kind is not None
            ):
                mac = item.mac
                found = [item.unit_key()] if item.unit_key() in needs_sync else []
            else:
                mac = item.mac if isinstance(item, BluetoothDevice) else item
                found = [key for key in needs_sync if key[1] == mac]

            if len(found) == 0:
                missing.append(mac)
            for key in found:
                units.setdefault(key, needs_sync[key])

        if len(missing) > 0:
            macs_msg = ", ".join(dict.fromkeys(missing))
            raise DeviceNotFoundError(f"Can't push {macs_msg}! Not found or already in sync!")

        return list(units.values())

    def push(self, device_or_mac_or_list, dry_run=False):
        """Copy pairing keys from source to target, write updates into target

        !updates target key store

        Args:
            device_or_mac_or_list (str|BluetoothDevice|list<str>|list<BluetoothDevice>)
                @see `_units_for_push`

        Returns:
            list<BluetoothDevice>: source devices of the pushed sync units, one per unit
                NOTE: with dry_run=True, the units that would be pushed

        Raises:
            DeviceNotFoundError
        """
        with self.no_cache():
            units = self._units_for_push(device_or_mac_or_list)
            devices_for_update = []
            for unit in units:
                unit["target"].copy_keys_from(unit["source"])
                devices_for_update.append(unit["target"])

            if dry_run is not True:
                self.target.write(devices_for_update)

            return [unit["source"] for unit in units]
