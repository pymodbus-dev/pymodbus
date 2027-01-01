"""Diagnostic record read/write."""

from __future__ import annotations

import struct
from copy import deepcopy
from typing import Any

from ..constants import ModbusStatus
from .device import DeviceInformationFactory
from .pdu import DefinePDU, FileRecord, ModbusPdu, StoreGet, StoreSet


@DefinePDU.add
class PDUreadExceptionStatus(ModbusPdu):
    """ReadExceptionStatus."""

    function_code = 0x07

    def __init__(
        self,
        *args: Any,
        status: int = 0,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.status: int = status or 0

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", status={self.status}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request:
            return 0 if lx < 2 else 2
        return 0 if lx < 3 else 3

    def to_bytes(self) -> bytes:
        """Encode the message."""
        return (
            self.preamble() + b""
            if self.is_request
            else self.preamble() + struct.pack(">B", self.status)
        )

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if not self.is_request:
            self.status = int(data[2])

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update internal data."""
        self.status = self.control.counters.summary()
        self.is_request = False
        return self


@DefinePDU.add
class PDUgetCommEventCounter(ModbusPdu):
    """GetCommEventCounter."""

    function_code = 0x0B

    def __init__(
        self,
        *args: Any,
        status: bool = True,
        count: int = 0,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.status = status
        self.count: int = count

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", count={self.count}, status={self.status}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request:
            return 0 if lx < 2 else 2
        return 0 if lx < 6 else 6

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if self.is_request:
            return self.preamble() + b""
        ready = ModbusStatus.READY if self.status else ModbusStatus.WAITING
        return self.preamble() + struct.pack(">HH", ready, self.count)

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if not self.is_request:
            ready, self.count = struct.unpack(">HH", data[2:6])
            self.status = ready == ModbusStatus.READY

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update internal data."""
        self.count = self.control.counters.Event
        self.is_request = False
        return self


@DefinePDU.add
class PDUgetCommEventLog(ModbusPdu):
    """GetCommEventLog."""

    function_code = 0x0C

    def __init__(
        self,
        *args: Any,
        status: bool = True,
        message_count: int = 0,
        event_count: int = 0,
        events: list[int] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.status = status
        self.message_count = message_count
        self.event_count = event_count
        self.events = events or []

    def __str__(self) -> str:
        """Build representation of pdu."""
        return (
            super().__str__()
            + f", status={self.status}, message_count={self.message_count}"
            + f", event_count={self.event_count}, events={self.events}"
        )

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request:
            return 0 if lx < 2 else 2
        return 0 if lx < 9 or lx < (leff := int(data[2]) + 3) else leff

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if self.is_request:
            return self.preamble() + b""
        ready = ModbusStatus.READY if self.status else ModbusStatus.WAITING
        packet = self.preamble() + struct.pack(">B", 6 + len(self.events))
        packet += struct.pack(">HHH", ready, self.event_count, self.message_count)
        packet += b"".join(struct.pack(">B", e) for e in self.events)
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            return None
        if (byte_count := int(data[2])) < 6:
            return f"Invalid byte count: {byte_count}"
        length = byte_count - 6
        status = struct.unpack(">H", data[3:5])[0]
        self.status = status == ModbusStatus.READY
        self.event_count = struct.unpack(">H", data[5:7])[0]
        self.message_count = struct.unpack(">H", data[7:9])[0]

        self.events = []
        for i in range(9, length + 9):
            self.events.append(int(data[i]))
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update internal data."""
        self.status = True
        self.message_count = self.control.counters.BusMessage
        self.event_count = self.control.counters.Event
        self.events = list(self.control.getEvents())
        self.is_request = False
        return self


ID_ON = 0xFF
ID_OFF = 0x00


@DefinePDU.add
class PDUreportDeviceId(ModbusPdu):
    """ReportDeviceId."""

    function_code = 0x11

    def __init__(
        self,
        *args: Any,
        identifier: bytes = b"\x00",
        status: bool = True,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.status = status
        self.identifier = identifier

    def __str__(self) -> str:
        """Build representation of pdu."""
        return (
            super().__str__() + f", status={self.status}, identifier={self.identifier}"
        )

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request:
            return 0 if lx < 2 else 2
        return 0 if lx < 4 or lx < (leff := int(data[2]) + 3) else leff

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if self.is_request:
            return self.preamble() + b""
        status = ID_ON if self.status else ID_OFF
        length = len(self.identifier) + 1
        packet = self.preamble() + struct.pack(">B", length)
        packet += self.identifier  # we assume it is already encoded
        packet += struct.pack(">B", status)
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            return None
        byte_count = int(data[2])
        if not 1 <= byte_count <= len(data) - 3:
            return f"byte_count {byte_count} outside 1..{len(data) - 1} "
        self.identifier = data[3 : byte_count + 2]
        status = int(data[-1])
        self.status = status == ID_ON
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update internal data."""
        information = DeviceInformationFactory.get(self.control)
        id_data = []
        for v_item in information.values():
            if isinstance(v_item, bytes):
                id_data.append(v_item)
            else:
                id_data.append(v_item.encode())

        identifier = b"-".join(id_data)
        self.identifier = identifier or b"Pymodbus"
        self.is_request = False
        return self


def verify_records(
    records: list[FileRecord], byte_count: int, limit: int
) -> str | None:
    """Verify that the records fit in one PDU."""
    if byte_count > limit:
        return f"Invalid records, {byte_count} bytes is more than {limit}"
    for record in records:
        if not 0 <= record.file_number <= 65535:
            return f"Invalid file_number({record.file_number})"
        if not 0 <= record.record_number <= 65535:
            return f"Invalid record_number({record.record_number})"
        if not 0 <= record.record_length <= 65535:
            return f"Invalid record_length({record.record_length})"
    return None


@DefinePDU.add
class PDUreadFileRecord(ModbusPdu):
    """ReadFileRecord."""

    function_code = 0x14
    MAX_BYTE_COUNT = 0xF5

    def __init__(
        self,
        *args: Any,
        records: list[FileRecord] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.records: list[FileRecord] = deepcopy(records) if records else []

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", records={self.records}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        _ = is_request
        return 0 if (lx := len(data)) < 6 or lx < (leff := int(data[2]) + 3) else leff

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if self.is_request:
            total = len(self.records) * 7
            if text := verify_records(self.records, total, self.MAX_BYTE_COUNT):
                self.raiseExp(text)
            packet = self.preamble() + struct.pack("B", total)
            for record in self.records:
                packet += struct.pack(
                    ">BHHH",
                    0x06,
                    record.file_number,
                    record.record_number,
                    record.record_length,
                )
        else:
            total = sum(len(record.record_data) + 2 for record in self.records)
            packet = self.preamble() + struct.pack("B", total)
            for record in self.records:
                packet += struct.pack(">BB", len(record.record_data) + 1, 0x06)
                packet += record.record_data
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            self.records = []
            if (byte_count := int(data[2])) + 3 != len(data) or byte_count % 7:
                return f"Invalid byte count: {byte_count}"
            for count in range(3, byte_count + 3, 7):
                decoded = struct.unpack(">BHHH", data[count : count + 7])
                if decoded[0] != 0x06:
                    return f"Invalid reference type: {decoded[0]}"
                record = FileRecord(
                    file_number=decoded[1],
                    record_number=decoded[2],
                )
                record.record_length = decoded[3]
                self.records.append(record)
        else:
            count = 3
            self.records.clear()
            if (byte_count := int(data[2])) + 3 != len(data):
                return f"Invalid byte count: {byte_count}"
            while count < byte_count + 3:
                calc_length = int(data[count])
                if not calc_length % 2 or count + 1 + calc_length > len(data):
                    return f"Invalid record length: {calc_length}"
                record = FileRecord(
                    record_data=data[count + 2 : count + 2 + calc_length - 1],
                )
                count += calc_length - 1 + 2
                self.records.append(record)
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get bits from datastore."""
        for record in self.records:
            record.record_data = b"SERVER DUMMY RECORD."
            record.record_length = len(record.record_data) // 2
        self.is_request = False
        return self


@DefinePDU.add
class PDUwriteFileRecord(ModbusPdu):
    """WriteFileRecord."""

    function_code = 0x15
    MAX_BYTE_COUNT = 0xFB

    def __init__(
        self,
        *args: Any,
        records: list[FileRecord] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.records: list[FileRecord] = records or []

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", records={self.records}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        _ = is_request
        return 0 if (lx := len(data)) < 6 or lx < (leff := int(data[2]) + 3) else leff

    def to_bytes(self) -> bytes:
        """Encode the message."""
        total_length = sum((record.record_length * 2) + 7 for record in self.records)
        if self.is_request and (
            text := verify_records(self.records, total_length, self.MAX_BYTE_COUNT)
        ):
            self.raiseExp(text)
        packet = self.preamble() + struct.pack("B", total_length)
        for record in self.records:
            packet += struct.pack(
                ">BHHH",
                0x06,
                record.file_number,
                record.record_number,
                record.record_length,
            )
            packet += record.record_data
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        self.records.clear()
        if (byte_count := int(data[2])) + 3 != len(data):
            return f"Invalid byte count: {byte_count}"
        count = 0
        while count < byte_count:
            if count + 7 > byte_count:
                return f"Invalid byte count: {byte_count}"
            decoded = struct.unpack(">BHHH", data[count + 3 : count + 10])
            if decoded[0] != 0x06:
                return f"Invalid reference type: {decoded[0]}"
            calc_length = decoded[3] * 2
            count += calc_length + 7
            if count > byte_count:
                return f"Invalid record length: {decoded[3]}"
            record = FileRecord(
                file_number=decoded[1],
                record_number=decoded[2],
                record_data=data[count + 3 - calc_length : count + 3],
            )
            record.record_length = decoded[3]
            self.records.append(record)
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get bits from datastore."""
        self.is_request = False
        return self


@DefinePDU.add
class PDUreadFifoQueue(ModbusPdu):
    """ReadFifoQueue."""

    function_code = 0x18

    def __init__(
        self,
        *args: Any,
        values: list[int] | None = None,
        address: int | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.values: list[int] = values or []
        self.address: int = address or 0

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", address={self.address}, values={self.values}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        byte_count = 4
        if (lx := len(data)) < byte_count:
            return 0
        if is_request:
            return byte_count
        if lx < 6:
            return 0
        byte_count += (int(data[2]) << 8) + int(data[3])
        return 0 if lx < byte_count else byte_count

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if self.is_request:
            return self.preamble() + struct.pack(">H", self.address)
        length = len(self.values)
        packet = self.preamble() + struct.pack(">HH", 2 + length * 2, length)
        for value in self.values:
            packet += struct.pack(">H", value)
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            self.address = struct.unpack(">H", data[2:])[0]
            return None
        self.values = []
        byte_count, count = struct.unpack(">HH", data[2:6])
        if byte_count + 4 != len(data):
            return f"Illegal bytecount {byte_count}"
        if 6 + count * 2 != len(data):
            return f"Invalid fifo count: {count}"
        for index in range(0, count):
            idx = 6 + index * 2
            self.values.append(struct.unpack(">H", data[idx : idx + 2])[0])
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get bits from datastore."""
        self.is_request = False
        self.values = [0, 1, 2, 3]  # server dummy response (should be in datastore)
        return self
