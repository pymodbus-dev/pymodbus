"""Test utilities."""

import struct

from pymodbus.utilities import hexlify_packets


class TestUtility:
    """Unittest for the pymod.utilities module."""

    def setup_method(self):
        """Initialize the test environment."""
        self.data = struct.pack(  # pylint: disable=attribute-defined-outside-init
            ">HHHH", 0x1234, 0x2345, 0x3456, 0x4567
        )
        self.string = (  # pylint: disable=attribute-defined-outside-init
            b"test the computation"
        )

    def teardown_method(self):
        """Clean up the test environment."""

    def test_hexlify_packets(self):
        """Test hexlify_packets."""
        assert hexlify_packets(b"123") == "0x31 0x32 0x33"
        assert hexlify_packets(None) == ""
