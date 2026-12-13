import copy


class BluetoothDevice:
    """Representation of bluetooth device

    Properties:
        klass (str)
        mac (str)
        name (str)
        pairing_key (str)
        ltk (str)
        rand (int)
        ediv (int)
        adapter_mac (str)
        source (str): kind of 'Windows', 'Linux'

    """

    def __init__(
        self,
        mac=None,
        name=None,
        pairing_key=None,
        adapter_mac=None,
        device_class=None,
        source=None,
        ltk=None,
        rand=None,
        ediv=None,
    ):
        # fmt: off
        self.source         = source
        self.klass          = device_class
        self.mac            = mac
        self.name           = name
        self.pairing_key    = pairing_key
        self.adapter_mac    = adapter_mac
        # bluetooth 5.1
        self.ltk            = ltk
        self.rand           = rand
        self.ediv           = ediv
        # fmt: on

    def __repr__(self):
        source = "?"
        if self.source is not None:
            source = self.source[0]
        return f"{self.__class__} {source} [{self.mac}] {self.name}"

    KIND_CLASSIC = "classic"
    KIND_LE = "le"

    @property
    def kind(self):
        """Which key the device has: a sync unit is (adapter_mac, mac, kind)

        Returns:
            str|None: KIND_CLASSIC for a LinkKey, KIND_LE for a LongTermKey, None without keys
                NOTE: a dual-mode device read from Linux is split into one device per kind,
                @see `split_by_kind`
        """
        if self.pairing_key is not None:
            return self.KIND_CLASSIC
        if self.ltk is not None:
            return self.KIND_LE
        return None

    def unit_key(self):
        """
        Returns:
            tuple: (adapter_mac, mac, kind), kind of ('A4:6B:6C:9D:E2:FB', 'E1:5A:7C:3B:9D:01', 'le')
        """
        return (self.adapter_mac, self.mac, self.kind)

    def split_by_kind(self):
        """Splits a dual-mode device (LinkKey and LongTermKey) into one device per key

        Windows stores the two keys apart, as a classic value and an LE subkey: each is synced
        on its own.

        Returns:
            list<BluetoothDevice>: [self] unless the device has both keys
        """
        if self.pairing_key is None or self.ltk is None:
            return [self]

        classic = copy.copy(self)
        classic.ltk = classic.rand = classic.ediv = None
        le = copy.copy(self)
        le.pairing_key = None
        return [classic, le]

    def copy_keys_from(self, other):
        """Takes over the pairing key and the long term key of given device"""
        # fmt: off
        self.pairing_key    = other.pairing_key
        self.ltk            = other.ltk
        self.rand           = other.rand
        self.ediv           = other.ediv
        # fmt: on

    def synced(self, other):
        if self.pairing_key:
            return self.pairing_key == other.pairing_key
        # EDiv=0 / Rand=0 are valid: BlueZ stores them for LE Secure Connections
        if self.ltk and self.rand is not None and self.ediv is not None:
            return self.ltk == other.ltk and self.rand == other.rand and self.ediv == other.ediv
        return False

    @classmethod
    def source_linux(cls):
        return "Linux"

    @classmethod
    def source_windows(cls):
        return "Windows"

    def is_source_linux(self):
        return self.source == "Linux"

    def is_source_windows(self):
        return self.source == "Windows"

    def has_pairing_key(self):
        return self.pairing_key is not None

    def has_any_key(self):
        """True when the device has a classic LinkKey or a BLE LongTermKey"""
        return self.pairing_key is not None or self.ltk is not None
