"""Test device."""

import pytest

from pymodbus.constants import DeviceInformation
from pymodbus.exceptions import ParameterException
from pymodbus.pdu.device import (
    CommunicationRestartEvent,
    DeviceInformationFactory,
    EnteredListenModeEvent,
    ModbusControlBlock,
    ModbusCountersHandler,
    ModbusDeviceIdentification,
    ModbusPlusStatistics,
    RemoteReceiveEvent,
    RemoteSendEvent,
)


class TestDevice:
    """Tests for the pymodbus.device module."""

    # -----------------------------------------------------------------------#
    #  Setup/TearDown
    # -----------------------------------------------------------------------#

    info: dict
    ident: ModbusDeviceIdentification
    control: ModbusControlBlock

    def setup_method(self):
        """Do setup."""
        self.info = {
            0x00: "Bashwork",  # VendorName
            0x01: "PTM",  # ProductCode
            0x02: "1.0",  # MajorMinorRevision
            0x03: "http://internets.com",  # VendorUrl
            0x04: "pymodbus",  # ProductName
            0x05: "bashwork",  # ModelName
            0x06: "pytest",  # UserApplicationName
            0x07: "x",  # reserved
            0x08: "x",  # reserved
            0x10: "reserved",  # reserved
            0x80: "custom1",  # device specific start
            0x82: "custom2",  # device specific
            0xFF: "customlast",  # device specific last
        }
        self.ident = ModbusDeviceIdentification(self.info)
        self.control = ModbusControlBlock()
        self.control.reset()

    def test_update_identity(self):
        """Test device identification reading."""
        self.control.Identity.update(self.ident)
        assert self.control.Identity.VendorName == "Bashwork"
        assert self.control.Identity.ProductCode == "PTM"
        assert self.control.Identity.MajorMinorRevision == "1.0"
        assert self.control.Identity.VendorUrl == "http://internets.com"
        assert self.control.Identity.ProductName == "pymodbus"
        assert self.control.Identity.ModelName == "bashwork"
        assert self.control.Identity.UserApplicationName == "pytest"

    def test_identities_do_not_share_data(self):
        """Test each identity keeps its own values."""
        first = ModbusDeviceIdentification(info_name={"VendorName": "first"})
        second = ModbusDeviceIdentification(info_name={"VendorName": "second"})
        assert first.VendorName == "first"
        assert second.VendorName == "second"

    def test_new_identity_does_not_change_server_identity(self):
        """Test creating an identity does not alter the control block."""
        self.control.Identity.update(self.ident)
        ModbusDeviceIdentification(info_name={"VendorName": "other"})
        assert self.control.Identity.VendorName == "Bashwork"

    def test_device_identification_factory(self):
        """Test device identification reading."""
        self.control.Identity.update(self.ident)
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.SPECIFIC, 0x00
        )
        assert result[0x00] == "Bashwork"

        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.BASIC, 0x00
        )
        assert result[0x00] == "Bashwork"
        assert result[0x01] == "PTM"
        assert result[0x02] == "1.0"

        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.REGULAR, 0x00
        )
        assert result[0x00] == "Bashwork"
        assert result[0x01] == "PTM"
        assert result[0x02] == "1.0"
        assert result[0x03] == "http://internets.com"
        assert result[0x04] == "pymodbus"
        assert result[0x05] == "bashwork"
        assert result[0x06] == "pytest"

    @pytest.mark.skip
    def test_device_identification_factory_lookup(self):  # pragma: no cover
        """Test device identification factory lookup."""
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.BASIC, 0x00
        )
        assert sorted(result.keys()) == [0x00, 0x01, 0x02]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.BASIC, 0x02
        )
        assert sorted(result.keys()) == [0x02]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.BASIC, 0x03
        )
        assert sorted(result.keys()) == [0x00, 0x01, 0x02]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.REGULAR, 0x00
        )
        assert sorted(result.keys()) == [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.REGULAR, 0x01
        )
        assert sorted(result.keys()) == [0x01, 0x02, 0x03, 0x04, 0x05, 0x06]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.REGULAR, 0x05
        )
        assert sorted(result.keys()) == [0x05, 0x06]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x00
        )
        assert sorted(result.keys()) == [
            0x00,
            0x01,
            0x02,
            0x03,
            0x04,
            0x05,
            0x06,
            0x80,
            0x82,
            0xFF,
        ]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x02
        )
        assert sorted(result.keys()) == [0x02, 0x03, 0x04, 0x05, 0x06, 0x80, 0x82, 0xFF]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x06
        )
        assert sorted(result.keys()) == [0x06, 0x80, 0x82, 0xFF]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x80
        )
        assert sorted(result.keys()) == [0x80, 0x82, 0xFF]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x82
        )
        assert sorted(result.keys()) == [0x82, 0xFF]
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.EXTENDED, 0x81
        )
        assert sorted(result.keys()) == [
            0x00,
            0x01,
            0x02,
            0x03,
            0x04,
            0x05,
            0x06,
            0x80,
            0x82,
            0xFF,
        ]

    def test_basic_commands(self):
        """Test device identification reading."""
        assert str(self.ident) == "DeviceIdentity"
        assert str(self.control) == "ModbusControl"

    def test_modbus_device_identification_get(self):
        """Test device identification reading."""
        assert self.ident[0x00] == "Bashwork"
        assert self.ident[0x01] == "PTM"
        assert self.ident[0x02] == "1.0"
        assert self.ident[0x03] == "http://internets.com"
        assert self.ident[0x04] == "pymodbus"
        assert self.ident[0x05] == "bashwork"
        assert self.ident[0x06] == "pytest"
        assert self.ident[0x07] != "x"
        assert self.ident[0x08] != "x"
        assert self.ident[0x10] != "reserved"
        assert not self.ident[0x54]
        assert 0x54 not in dict(self.ident)

    def test_modbus_device_identification_summary(self):
        """Test device identification summary creation."""
        summary = sorted(self.ident.summary().values())
        expected = sorted(list(self.info.values())[:0x07])  # remove private
        assert summary == expected

    def test_modbus_device_identification_set(self):
        """Test a device identification writing."""
        self.ident[0x07] = "y"
        self.ident[0x08] = "y"
        self.ident[0x10] = "public"
        self.ident[0x54] = "testing"

        assert self.ident[0x07] != "y"
        assert self.ident[0x08] != "y"
        assert self.ident[0x10] == "public"
        assert self.ident[0x54] == "testing"

    def test_modbus_device_identification_properties(self):
        """Test every identification property reads and writes its own object."""
        names = [
            "VendorName",
            "ProductCode",
            "MajorMinorRevision",
            "VendorUrl",
            "ProductName",
            "ModelName",
            "UserApplicationName",
        ]
        ident = ModbusDeviceIdentification()
        for index, name in enumerate(names):
            setattr(ident, name, f"value {index}")
            assert getattr(ident, name) == f"value {index}"
            assert ident[index] == f"value {index}"

    def test_modbus_control_block_ascii_modes(self):
        """Test a server control block ascii mode."""
        self.control.Mode = "RTU"
        assert self.control.Mode == "RTU"
        assert ModbusControlBlock().Mode == "ASCII"
        self.control.Mode = "FAKE"
        assert self.control.Mode != "FAKE"

    def test_modbus_control_block_counters(self):
        """Tests the MCB counters methods."""
        assert self.control.Counter.BusMessage == 0
        for _ in range(10):
            self.control.Counter.BusMessage += 1
            self.control.Counter.DeviceMessage += 1
        assert self.control.Counter.BusMessage == 10
        assert not ModbusControlBlock().Counter.BusMessage
        self.control.Counter.BusMessage = 0x00
        assert not self.control.Counter.BusMessage
        assert self.control.Counter.DeviceMessage == 10
        self.control.Counter.reset()
        assert not self.control.Counter.DeviceMessage

    def test_modbus_control_block_update(self):
        """Tests the MCB counters update methods."""
        values = {"DeviceMessage": 5, "BusMessage": 5}
        self.control.Counter.BusMessage += 1
        self.control.Counter.DeviceMessage += 1
        self.control.Counter.update(values)
        assert self.control.Counter.DeviceMessage == 6
        assert self.control.Counter.BusMessage == 6

    def test_modbus_control_block_iterator(self):
        """Tests the MCB counters iterator."""
        self.control.Counter.reset()
        for _, count in self.control:
            assert not count

    def test_modbus_counters_handler_iterator(self):
        """Tests the MCB counters iterator."""
        self.control.Counter.reset()
        for _, count in self.control.Counter:
            assert not count

    def test_modbus_counters_handler_names(self):
        """Test the counter names from the iterator are accepted by update."""
        self.control.Counter.reset()
        self.control.Counter.BusExceptionError = 2
        self.control.Counter.DeviceNAK = 3
        counters = dict(self.control.Counter)
        assert counters["BusExceptionError"] == 2
        assert counters["DeviceNAK"] == 3
        self.control.Counter.update(counters)
        assert self.control.Counter.BusExceptionError == 4
        assert self.control.Counter.DeviceNAK == 6

    def test_modbus_control_block_counter_summary(self):
        """Tests retrieving the current counter summary."""
        assert not self.control.Counter.summary()
        for _ in range(10):
            self.control.Counter.BusMessage += 1
            self.control.Counter.DeviceMessage += 1
            self.control.Counter.DeviceNAK += 1
            self.control.Counter.BusCharacterOverrun += 1
        assert self.control.Counter.summary() == 0xA9
        self.control.Counter.reset()
        assert not self.control.Counter.summary()

    def test_modbus_control_block_counter_summary_excludes_event(self):
        """Test counter summary stays within one byte when Event is non-zero."""
        self.control.addEvent(RemoteReceiveEvent())
        assert self.control.Counter.Event == 1
        assert self.control.Counter.summary() == 0x00

        self.control.Counter.BusMessage += 1
        self.control.Counter.DeviceMessage += 1
        self.control.Counter.DeviceNAK += 1
        self.control.Counter.BusCharacterOverrun += 1
        assert self.control.Counter.summary() == 0xA9

        for name, _ in self.control.Counter:
            setattr(self.control.Counter, name, 1)
        assert self.control.Counter.summary() == 0xFF

    def test_modbus_counters_handler_properties(self):
        """Test every counter property reads and writes its own counter."""
        names = [
            "BusMessage",
            "BusCommunicationError",
            "BusExceptionError",
            "DeviceMessage",
            "DeviceNoResponse",
            "DeviceNAK",
            "DEVICE_BUSY",
            "BusCharacterOverrun",
            "Event",
        ]
        counters = ModbusCountersHandler()
        for index, name in enumerate(names):
            setattr(counters, name, index + 1)
            assert getattr(counters, name) == index + 1
            assert counters.stat_data[index] == index + 1

    def test_modbus_control_block_listen(self):
        """Test the MCB listen flag methods."""
        self.control.ListenOnly = False
        assert not self.control.ListenOnly
        self.control.ListenOnly = not self.control.ListenOnly
        assert self.control.ListenOnly

    def test_modbus_control_block_delimiter(self):
        """Tests the MCB delimiter setting methods."""
        try:
            self.control.Delimiter = b"\r"
            assert self.control.Delimiter == b"\r"
            self.control.Delimiter = "="
            assert self.control.Delimiter == b"="
            self.control.Delimiter = 61
            assert self.control.Delimiter == b"="
        finally:
            self.control.Delimiter = b"\n"

    def test_modbus_control_block_diagnostic(self):
        """Tests the MCB delimiter setting methods."""
        assert self.control.getDiagnosticRegister() == [False] * 16
        for i in (1, 3, 4, 6):
            self.control.setDiagnostic({i: True})
        assert self.control.getDiagnostic(1)
        assert not self.control.getDiagnostic(2)
        actual = [False, True, False, True, True, False, True] + [False] * 9
        assert actual == self.control.getDiagnosticRegister()
        for i in range(16):
            self.control.setDiagnostic({i: False})

    def test_modbus_control_block_diagnostic_bit_zero(self):
        """Test bit 0 of the diagnostic register can be read."""
        assert not self.control.getDiagnostic(0)
        self.control.setDiagnostic({0: True})
        assert self.control.getDiagnostic(0)
        assert self.control.getDiagnosticRegister()[0]

    def test_modbus_control_block_invalid_diagnostic(self):
        """Tests querying invalid MCB counters methods."""
        assert not self.control.getDiagnostic(-1)
        assert not self.control.getDiagnostic(17)
        assert not self.control.getDiagnostic(None)
        assert not self.control.getDiagnostic([1, 2, 3])  # type: ignore[arg-type]

    def test_clearing_control_events(self):
        """Test adding and clearing modbus events."""
        assert self.control.Events == []
        event = RemoteReceiveEvent()
        self.control.addEvent(event)
        assert self.control.Events == [event]
        assert self.control.Counter.Event == 1
        self.control.clearEvents()
        assert self.control.Events == []
        assert self.control.Counter.Event == 1

    def test_retrieving_control_events(self):
        """Test adding and removing a host."""
        assert self.control.Events == []
        event = RemoteReceiveEvent()
        self.control.addEvent(event)
        assert self.control.Events == [event]
        packet = self.control.getEvents()
        assert packet == b"\x80"

    def test_modbus_plus_statistics(self):
        """Test device identification reading."""
        default = [0x0000] * 55
        statistics = ModbusPlusStatistics()
        assert default == statistics.encode()
        statistics.reset()
        assert default == statistics.encode()
        assert default == self.control.Plus.encode()
        statistics.stat_data["node_type_id"][0] = 1
        assert default == self.control.Plus.encode()
        assert default == ModbusPlusStatistics().encode()

    def test_modbus_plus_statistics_helpers(self):
        """Test modbus plus statistics helper methods."""
        statistics = ModbusPlusStatistics()
        summary = [
            [0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0],
            [0],
            [0],
            [0],
            [0, 0],
            [0],
            [0],
            [0],
            [0],
            [0],
            [0],
            [0],
            [0, 0],
            [0],
            [0],
            [0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0],
            [0],
            [0, 0],
            [0],
            [0],
            [0],
            [0],
            [0, 0],
            [0],
            [0],
            [0],
            [0],
            [0],
            [0, 0],
            [0],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]
        stats_summary = list(statistics.summary())
        assert sorted(summary) == sorted(stats_summary)
        assert not sum(sum(value[1]) for value in statistics)

    def test_device_info_name(self):
        """Test setting of info_name."""
        name = "Maintainer"
        info = ModbusDeviceIdentification(info_name={"VendorName": name})
        assert name == info.VendorName


class TestEvents:
    """Tests events."""

    def test_remote_receive_event(self):
        """Test remove receive event."""
        event = RemoteReceiveEvent()
        event.decode(b"\x70")
        assert event.overrun
        assert event.listen
        assert event.broadcast

    def test_remote_receive_event_encode(self):
        """Test remote receive event encode, bit 7 set and flags in bits 4-6."""
        assert RemoteReceiveEvent().encode() == b"\x80"
        assert RemoteReceiveEvent(overrun=True).encode() == b"\x90"
        assert RemoteReceiveEvent(listen=True).encode() == b"\xa0"
        assert RemoteReceiveEvent(broadcast=True).encode() == b"\xc0"
        event = RemoteReceiveEvent(overrun=True, listen=True, broadcast=True)
        result = event.encode()
        assert result == b"\xf0"
        event = RemoteReceiveEvent()
        event.decode(result)
        assert event.overrun
        assert event.listen
        assert event.broadcast

    def test_remote_sent_event(self):
        """Test remote sent event."""
        event = RemoteSendEvent()
        result = event.encode()
        assert result == b"\x40"
        event.decode(b"\x7f")
        assert event.read
        assert event.device_abort
        assert event.device_busy
        assert event.device_nak
        assert event.write_timeout
        assert event.listen

    def test_remote_sent_event_encode(self):
        """Test remote sent event encode."""
        arguments = {
            "read": True,
            "device_abort": True,
            "device_busy": True,
            "device_nak": True,
            "write_timeout": True,
            "listen": True,
        }
        event = RemoteSendEvent(**arguments)
        result = event.encode()
        assert result == b"\x7f"

    def test_entered_listen_mode_event(self):
        """Test entered listen mode event."""
        event = EnteredListenModeEvent()
        result = event.encode()
        assert result == b"\x04"
        event.decode(b"\x04")
        assert event.value == 0x04
        with pytest.raises(ParameterException):
            event.decode(b"\x00")

    def test_communication_restart_event(self):
        """Test communication restart event."""
        event = CommunicationRestartEvent()
        result = event.encode()
        assert result == b"\x00"
        event.decode(b"\x00")
        assert not event.value
        with pytest.raises(ParameterException):
            event.decode(b"\x04")
