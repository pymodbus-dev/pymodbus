"""Test device."""

import pytest

from pymodbus.constants import DeviceInformation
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
        self.control.identity.update(self.ident)
        assert self.control.identity.VendorName == "Bashwork"
        assert self.control.identity.ProductCode == "PTM"
        assert self.control.identity.MajorMinorRevision == "1.0"
        assert self.control.identity.VendorUrl == "http://internets.com"
        assert self.control.identity.ProductName == "pymodbus"
        assert self.control.identity.ModelName == "bashwork"
        assert self.control.identity.UserApplicationName == "pytest"

    def test_identities_do_not_share_data(self):
        """Test each identity keeps its own values."""
        first = ModbusDeviceIdentification(info_name={"VendorName": "first"})
        second = ModbusDeviceIdentification(info_name={"VendorName": "second"})
        assert first.VendorName == "first"
        assert second.VendorName == "second"

    def test_new_identity_does_not_change_server_identity(self):
        """Test creating an identity does not alter the control block."""
        self.control.identity.update(self.ident)
        ModbusDeviceIdentification(info_name={"VendorName": "other"})
        assert self.control.identity.VendorName == "Bashwork"

    def test_device_identification_factory(self):
        """Test device identification reading."""
        self.control.identity.update(self.ident)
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

        # an extended object id is not a regular object, restart at object 0
        result = DeviceInformationFactory.get(
            self.control, DeviceInformation.REGULAR, 0x80
        )
        assert sorted(result.keys()) == [0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06]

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
        self.control.mode = "RTU"
        assert self.control.mode == "RTU"
        assert ModbusControlBlock().mode == "ASCII"

    def test_modbus_control_block_counters(self):
        """Tests the MCB counters methods."""
        assert self.control.counters.BusMessage == 0
        for _ in range(10):
            self.control.counters.BusMessage += 1
            self.control.counters.DeviceMessage += 1
        assert self.control.counters.BusMessage == 10
        assert not ModbusControlBlock().counters.BusMessage
        self.control.counters.BusMessage = 0x00
        assert not self.control.counters.BusMessage
        assert self.control.counters.DeviceMessage == 10
        self.control.counters.reset()
        assert not self.control.counters.DeviceMessage

    def test_modbus_control_block_update(self):
        """Tests the MCB counters update methods."""
        values = {"DeviceMessage": 5, "BusMessage": 5}
        self.control.counters.BusMessage += 1
        self.control.counters.DeviceMessage += 1
        self.control.counters.update(values)
        assert self.control.counters.DeviceMessage == 6
        assert self.control.counters.BusMessage == 6

    def test_modbus_control_block_iterator(self):
        """Tests the MCB counters iterator."""
        self.control.counters.reset()
        for _, count in self.control:
            assert not count

    def test_modbus_counters_handler_iterator(self):
        """Tests the MCB counters iterator."""
        self.control.counters.reset()
        for _, count in self.control.counters:
            assert not count

    def test_modbus_counters_handler_names(self):
        """Test the counter names from the iterator are accepted by update."""
        self.control.counters.reset()
        self.control.counters.BusExceptionError = 2
        self.control.counters.DeviceNAK = 3
        counters = dict(self.control.counters)
        assert counters["BusExceptionError"] == 2
        assert counters["DeviceNAK"] == 3
        self.control.counters.update(counters)
        assert self.control.counters.BusExceptionError == 4
        assert self.control.counters.DeviceNAK == 6

    def test_modbus_control_block_counter_summary(self):
        """Tests retrieving the current counter summary."""
        assert not self.control.counters.summary()
        for _ in range(10):
            self.control.counters.BusMessage += 1
            self.control.counters.DeviceMessage += 1
            self.control.counters.DeviceNAK += 1
            self.control.counters.BusCharacterOverrun += 1
        assert self.control.counters.summary() == 0xA9
        self.control.counters.reset()
        assert not self.control.counters.summary()

    def test_modbus_control_block_counter_summary_excludes_event(self):
        """Test counter summary stays within one byte when Event is non-zero."""
        self.control.addEvent(RemoteReceiveEvent())
        assert self.control.counters.Event == 1
        assert self.control.counters.summary() == 0x00

        self.control.counters.BusMessage += 1
        self.control.counters.DeviceMessage += 1
        self.control.counters.DeviceNAK += 1
        self.control.counters.BusCharacterOverrun += 1
        assert self.control.counters.summary() == 0xA9

        for name, _ in self.control.counters:
            setattr(self.control.counters, name, 1)
        assert self.control.counters.summary() == 0xFF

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
        self.control.listen_only = False
        assert not self.control.listen_only
        self.control.listen_only = not self.control.listen_only
        assert self.control.listen_only

    def test_clearing_control_events(self):
        """Test adding and clearing modbus events."""
        assert self.control.events == []
        event = RemoteReceiveEvent()
        self.control.addEvent(event)
        assert self.control.events == [event]
        assert self.control.counters.Event == 1
        self.control.clearEvents()
        assert self.control.events == []
        assert self.control.counters.Event == 1

    def test_event_counter_continues_when_event_log_is_full(self):
        """Test the event counter is not limited to the 64 events kept in the log."""
        for _ in range(100):
            self.control.addEvent(RemoteReceiveEvent())
        assert len(self.control.events) == 64
        assert self.control.counters.Event == 100

    def test_retrieving_control_events(self):
        """Test adding and removing a host."""
        assert self.control.events == []
        event = RemoteReceiveEvent()
        self.control.addEvent(event)
        assert self.control.events == [event]
        packet = self.control.getEvents()
        assert packet == b"\x80"

    def test_modbus_plus_statistics(self):
        """Test device identification reading."""
        default = [0x0000] * 55
        statistics = ModbusPlusStatistics()
        assert default == statistics.encode()
        statistics.reset()
        assert default == statistics.encode()
        assert default == self.control.plus.encode()
        statistics.stat_data["node_type_id"][0] = 1
        assert default == self.control.plus.encode()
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
        with pytest.raises(TypeError):
            event.decode(b"\x00")

    def test_communication_restart_event(self):
        """Test communication restart event."""
        event = CommunicationRestartEvent()
        result = event.encode()
        assert result == b"\x00"
        event.decode(b"\x00")
        assert not event.value
        with pytest.raises(TypeError):
            event.decode(b"\x04")
