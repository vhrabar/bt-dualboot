import sys
from contextlib import contextmanager

from bt_dualboot.bluetooth_device import BluetoothDevice


class DeviceNotFoundError(Exception):
    pass


class BtSyncManager:
    """Provides service for syncing of bluetooth pairing keys from a source to a target key store

    The CLI syncs Linux (source) to Windows (target).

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
            dict<MAC:list<BluetoothDevice>>:
                key: device MAC
                value: (source_device, target_device) pair of BluetoothDevice instances
        """
        if self.index_cache is not None:
            return self.index_cache

        index = {}

        # fmt: off
        source_devices = self.source.get_devices()
        target_devices = self.target.get_devices()
        # fmt: on

        for device in source_devices:
            if device.mac not in index:
                index[device.mac] = []
            index[device.mac].append(device)

        problem_devices_macs = [mac for mac, devices in index.items() if len(devices) > 1]

        if len(problem_devices_macs) > 0:
            # fmt: off
            print(
                f"WARNING: Following devices paired on {self.source.name} for multiple BT-adapters: {', '.join(problem_devices_macs)}",
                file=sys.stderr
            )
            # fmt: on

        for device in target_devices:
            if device.mac not in index:
                index[device.mac] = []
            index[device.mac].append(device)

        problem_devices_macs = [mac for mac, devices in index.items() if len(devices) > 2]

        if len(problem_devices_macs) > 0:
            # fmt: off
            print(
                f"WARNING: Following devices paired on {self.target.name} for multiple BT-adapters: {', '.join(problem_devices_macs)}",
                file=sys.stderr
            )
            # fmt: on

        self.index_cache = index
        return self.index_cache

    def _is_from_source(self, device):
        return device.source == self.source.name

    def devices_both_synced(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which have the same pairing_key in source and target
        """

        index = self._index_devices()

        common_devices_macs = [mac for mac, devices in index.items() if len(devices) == 2]
        synced_devices = [
            index[mac][0] for mac in common_devices_macs if index[mac][0].synced(index[mac][1])
        ]

        return synced_devices

    def devices_needs_sync(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which exist both in source and target, but have different pairing keys
        """
        index = self._index_devices()

        common_devices_macs = [mac for mac, devices in index.items() if len(devices) == 2]
        needs_sync_devices = [
            index[mac][0] for mac in common_devices_macs if not index[mac][0].synced(index[mac][1])
        ]

        return needs_sync_devices

    def devices_absent_windows(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which only exist in source and have a pairing key or a long term key
        """

        index = self._index_devices()
        single_source_devices = [
            devices[0]
            for mac, devices in index.items()
            if len(devices) == 1 and self._is_from_source(devices[0]) and devices[0].has_any_key()
        ]
        return single_source_devices

    def devices_without_pairingkey(self):
        """
        !uses cached

        Returns:
            list<BluetoothDevice>: which only exist in source but have neither a pairing key nor a long term key
        """

        index = self._index_devices()
        no_key_devices = [
            devices[0]
            for mac, devices in index.items()
            if len(devices) == 1 and self._is_from_source(devices[0]) and not devices[0].has_any_key()
        ]
        return no_key_devices

    def _param_get_macs_list(self, device_or_mac_or_list):
        """Align plural argument to list of devices MACs

        Args:
            device_or_mac_or_list (str|BluetoothDevice|list<str>|list<BluetoothDevice>)

        Returns:
            list<str>: list of devices MACs like ["B6:C2:D3:E5:F2:0D", ...]
        """
        # handling: type|list<type> pluralism
        target_items_dirty = device_or_mac_or_list
        if not isinstance(target_items_dirty, list):
            target_items_dirty = [target_items_dirty]

        # handling: list<str>|list<BluetoothDevice> pluralism
        target_items_macs = []
        for item in target_items_dirty:
            if isinstance(item, BluetoothDevice):
                target_items_macs.append(item.mac)
            else:
                target_items_macs.append(item)

        return target_items_macs

    def push(self, device_or_mac_or_list, dry_run=False):
        """Copy pairing keys from source to target, write updates into target

        !updates target key store

        Args:
            device_or_mac_or_list (str|BluetoothDevice|list<str>|list<BluetoothDevice>)

        Raises:
            DeviceNotFoundError
        """
        target_items_macs = self._param_get_macs_list(device_or_mac_or_list)

        with self.no_cache():
            index = self._index_devices()

            needs_sync_macs = [device.mac for device in self.devices_needs_sync()]
            absent_in_needs_sync = set(target_items_macs) - set(needs_sync_macs)
            if len(absent_in_needs_sync) > 0:
                macs_msg = ", ".join(list(absent_in_needs_sync))
                raise DeviceNotFoundError(f"Can't push {macs_msg}! Not found or already in sync!")

            devices_for_update = []
            for device_mac in target_items_macs:
                if device_mac not in index:
                    raise DeviceNotFoundError(f"Can't push {device_mac}! Not found!")

                device_source, device_target = index[device_mac]

                if not self._is_from_source(device_source):
                    raise DeviceNotFoundError(
                        f"Can't push {device_mac}! Not found on {self.source.name}!"
                    )

                if device_target is None:
                    raise DeviceNotFoundError(
                        f"Can't push {device_mac}! Not found on {self.target.name}!"
                    )

                device_target.copy_keys_from(device_source)
                devices_for_update.append(device_target)

            if dry_run is not True:
                self.target.write(devices_for_update)
            else:
                print(
                    f"> DRY RUN: push devices {', '.join([device.mac for device in devices_for_update])}"
                )
