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
