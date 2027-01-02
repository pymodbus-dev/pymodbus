"""Diagnostic Record Read/Write."""

from __future__ import annotations

import struct
from typing import Any

from ..constants import (
    CLEAR_STATISTICS,
    GET_STATISTICS,
    DeviceInformation,
    ExcCodes,
    MoreData,
)
from .device import (
    CommunicationRestartEvent,
    DeviceInformationFactory,
    EnteredListenModeEvent,
    ModbusControlBlock,
)
from .pdu import DefinePDU, ModbusPdu, PDUexception, StoreGet, StoreSet


@DefinePDU.add
class PDUdiagnostic(ModbusPdu):
    """Diagnostic base."""

    function_code = 0x08

    def __init__(
        self,
        *args: Any,
        message: bytes | int | list[int] | tuple[int, ...] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        if isinstance(message, int):
            self.message = message.to_bytes(2, "big")
        elif isinstance(message, (list, tuple)):
            packet = b""
            for piece in message:
                packet += struct.pack(">H", piece)
            self.message = packet
        else:
            self.message = message or b"\x00\x00"

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", message={self.message}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        _ = is_request
        return 0 if len(data) < 6 else 6

    @classmethod
    def decode_sub_function_code(cls, data: bytes) -> int:
        """Decode sub function code."""
        return int.from_bytes(data[2:4], "big")

    def to_bytes(self) -> bytes:
        """Encode the message."""
        return (
            self.preamble() + struct.pack(">H", self.sub_function_code) + self.message
        )

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        (self.sub_function_code,) = struct.unpack(">H", data[2:4])
        self.message = data[4:]

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """get/set info in control."""
        _ = control

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update internal data."""
        self.is_request = False
        self.sub_build_response(self.control)
        return self


@DefinePDU.add
class PDUreturnQueryData(PDUdiagnostic):
    """ReturnQueryData."""

    sub_function_code = 0x0000

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU, the data field has no fixed length."""
        _ = is_request
        return 0 if (lx := len(data)) < 6 else lx


@DefinePDU.add
class PDUrestartCommunicationsOption(PDUdiagnostic):
    """RestartCommunicationsOption."""

    sub_function_code = 0x0001

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        control.listen_only = False
        control.counters.reset()
        if self.message == b"\xff\x00":
            control.clearEvents()
        control.addEvent(CommunicationRestartEvent())


@DefinePDU.add
class PDUreturnDiagnosticRegister(PDUdiagnostic):
    """ReturnDiagnosticRegister."""

    sub_function_code = 0x0002

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        bits = control.diagnostic
        register = sum(1 << i for i, bit in enumerate(bits) if bit)
        self.message = register.to_bytes(2, "big")


@DefinePDU.add
class PDUchangeAsciiInputDelimiter(PDUdiagnostic):
    """ChangeAsciiInputDelimiter."""

    sub_function_code = 0x0003

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        char = self.message[0:1]
        control.delimiter = char


@DefinePDU.add
class PDUforceListenOnlyMode(PDUdiagnostic):
    """ForceListenOnlyMode."""

    sub_function_code = 0x0004

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        control.listen_only = True
        control.addEvent(EnteredListenModeEvent())


@DefinePDU.add
class PDUclearCounters(PDUdiagnostic):
    """ClearCounters."""

    sub_function_code = 0x000A

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        control.reset()


@DefinePDU.add
class PDUreturnBusMessageCount(PDUdiagnostic):
    """ReturnBusMessageCount."""

    sub_function_code = 0x000B

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.BusMessage).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnBusCommunicationErrorCount(PDUdiagnostic):
    """ReturnBusCommunicationErrorCount."""

    sub_function_code = 0x000C

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.BusCommunicationError).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnBusExceptionErrorCount(PDUdiagnostic):
    """ReturnBusExceptionErrorCount."""

    sub_function_code = 0x000D

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.BusExceptionError).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnDeviceMessageCount(PDUdiagnostic):
    """ReturnDeviceMessageCount."""

    sub_function_code = 0x000E

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.DeviceMessage).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnDeviceNoResponseCount(PDUdiagnostic):
    """ReturnDeviceNoResponseCount."""

    sub_function_code = 0x000F

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.DeviceNoResponse).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnDeviceNAKCount(PDUdiagnostic):
    """ReturnDeviceNAKCount."""

    sub_function_code = 0x0010

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.DeviceNAK).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnDeviceBusyCount(PDUdiagnostic):
    """ReturnDeviceBusyCount."""

    sub_function_code = 0x0011

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.DEVICE_BUSY).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnDeviceBusCharacterOverrunCount(PDUdiagnostic):
    """ReturnDeviceBusCharacterOverrunCount."""

    sub_function_code = 0x0012

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.BusCharacterOverrun).to_bytes(2, "big")


@DefinePDU.add
class PDUreturnIopOverrunCount(PDUdiagnostic):
    """ReturnIopOverrunCount."""

    sub_function_code = 0x0013

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        self.message = int(control.counters.BusCharacterOverrun).to_bytes(2, "big")


@DefinePDU.add
class PDUclearOverrunCount(PDUdiagnostic):
    """ClearOverrunCount."""

    sub_function_code = 0x0014

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        control.counters.BusCharacterOverrun = 0x0000


@DefinePDU.add
class PDUgetClearModbusPlus(PDUdiagnostic):
    """GetClearModbusPlus."""

    sub_function_code = 0x0015

    def __init__(
        self,
        *args: Any,
        getclear: bytes = GET_STATISTICS,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.getclear = getclear

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request or data[4:6] == CLEAR_STATISTICS:
            return 0 if lx < 6 else 6
        return 0 if lx < 8 or lx < (leff := 8 + data[7]) else leff

    def sub_build_response(self, control: ModbusControlBlock) -> None:
        """Get/set info in control."""
        if self.getclear == CLEAR_STATISTICS:
            control.plus.reset()
        else:
            self.message = b""
            for piece in control.plus.encode():
                self.message += struct.pack(">H", piece)

    def to_bytes(self) -> bytes:
        """Encode a diagnostic response."""
        code = self.getclear
        if self.getclear == CLEAR_STATISTICS:
            pass
        elif self.getclear == GET_STATISTICS:
            if not self.is_request:
                code = (
                    GET_STATISTICS + struct.pack(">H", len(self.message)) + self.message
                )
        else:
            self.raiseExp(
                "getclear= must be either CLEAR_STATISTICS or GET_STATISTICS."
            )
        return self.preamble() + struct.pack(">H", self.sub_function_code) + code

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        (self.sub_function_code,) = struct.unpack(">H", data[2:4])
        self.getclear = data[4:6]
        if self.getclear not in (CLEAR_STATISTICS, GET_STATISTICS):
            return "getclear code illegal, only CLEAR_STATISTICS, GET_STATISTICS are allowed."
        if self.is_request or self.getclear == CLEAR_STATISTICS:
            self.message = b""
            return None
        (byte_count,) = struct.unpack(">H", data[6:8])
        if 8 + byte_count != (x := len(data)):
            return f"Byte_count wrong  8 + {byte_count} != {x} (length of message)."
        self.message = data[8:]
        return None

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", getclear={self.getclear.hex()}"


class _OutOfSpaceException(Exception):
    """Internal out of space exception."""

    # This exception exists here as a simple, local way to manage response
    # length control for the only MODBUS command which requires it under
    # standard, non-error conditions.
    #
    # See Page 5/50 of MODBUS Application Protocol Specification V1.1b3.

    def __init__(self, oid: int) -> None:
        self.oid = oid
        super().__init__()
        self.oid = oid


@DefinePDU.add
class PDUreadDeviceInformation(ModbusPdu):
    """Base PDU for dispatching Encapsulated Interface Transport messages."""

    function_code = 0x2B
    sub_function_code = 0x0E

    def __init__(
        self,
        *args: Any,
        read_code: int | None = None,
        object_id: int = 0,
        information: dict[int, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(*args, **kwargs)
        self.read_code = read_code or int(DeviceInformation.BASIC)
        self.object_id = object_id
        self.information: dict[int, Any] = information or {}
        self.conformity = 0x83  # I support everything right now
        self.next_object_id = 0x00
        self.more_follows = MoreData.NOTHING

    def verify(self) -> str | None:
        """Verify params."""
        if self.is_request:
            if not 0 <= self.read_code <= 255:
                return f"Invalid read_code({self.read_code})"
            if not 0 <= self.object_id <= 255:
                return f"Invalid object_id({self.object_id})"
        return None

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + (
            f", read_code={self.read_code}, "
            + f"object_id={self.object_id}, "
            + f"information={self.information}, "
            + f"conformity={self.conformity}, "
            + f"next_object_id={self.next_object_id}, "
            + f"more_follows={self.more_follows}"
        )

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        lx = len(data)
        if is_request:
            return 0 if lx < 5 else 5
        if lx < (size := 8):
            return 0
        count = int(data[7])
        while count > 0:
            if lx < size + 2:
                return 0
            _, object_length = struct.unpack(">BB", data[size : size + 2])
            size += object_length + 2
            if lx < size:
                return 0
            count -= 1
        return size

    @classmethod
    def decode_sub_function_code(cls, data: bytes) -> int:
        """Decode sub function code."""
        return int(data[2])

    @staticmethod
    def _encode_object(
        object_id: int, data: str | bytes | ModbusPdu, space_left: int
    ) -> tuple[bytes, int]:
        """Encode object, return encoded object and remaining space."""
        if isinstance(data, str):
            data = data.encode()
        elif not isinstance(data, bytes):
            data = data.to_bytes()
        data_len = len(data)
        space_left -= 2 + data_len
        if space_left < 0:
            raise _OutOfSpaceException(object_id)
        encoded_obj = struct.pack(">BB", object_id, data_len)
        encoded_obj += data
        return encoded_obj, space_left

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if text := self.verify():
            self.raiseExp(text)
        if self.is_request:
            packet = self.preamble() + struct.pack(
                ">BBB", self.sub_function_code, self.read_code, self.object_id
            )
            return packet
        packet = self.preamble() + struct.pack(
            ">BBB", self.sub_function_code, self.read_code, self.conformity
        )
        objects = b""
        number_of_objects = 0
        # a PDU is max 253 bytes, 7 are used by the function code and the header
        space_left = 253 - 7
        more_follows = MoreData.NOTHING
        next_object_id = 0x00
        try:
            for object_id, data in iter(self.information.items()):
                if isinstance(data, list):
                    for item in data:
                        encoded_obj, space_left = self._encode_object(
                            object_id, item, space_left
                        )
                        objects += encoded_obj
                        number_of_objects += 1
                else:
                    encoded_obj, space_left = self._encode_object(
                        object_id, data, space_left
                    )
                    objects += encoded_obj
                    number_of_objects += 1
        except _OutOfSpaceException as exc:
            next_object_id = exc.oid
            more_follows = MoreData.KEEP_READING
        self.more_follows = more_follows
        self.next_object_id = next_object_id

        packet += struct.pack(">BBB", more_follows, next_object_id, number_of_objects)
        packet += objects
        return packet

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            self.read_code, self.object_id = struct.unpack(">BB", data[3:5])
            return self.verify()
        (
            self.read_code,
            self.conformity,
            self.more_follows,
            self.next_object_id,
        ) = struct.unpack(">BBBB", data[3:7])
        self.information.clear()
        count = 8  # skip the header information
        while count < len(data):
            object_id, object_length = struct.unpack(">BB", data[count : count + 2])
            count += object_length + 2
            if object_id not in self.information:
                self.information[object_id] = data[count - object_length : count]
            elif isinstance(self.information[object_id], list):
                self.information[object_id].append(data[count - object_length : count])
            else:
                self.information[object_id] = [
                    self.information[object_id],
                    data[count - object_length : count],
                ]
        return self.verify()

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Update diagnostic request on the given device."""
        if not 0x00 <= self.object_id <= 0xFF:
            return PDUexception(self.dev_id, self.function_code, ExcCodes.ILLEGAL_VALUE)
        if not 0x01 <= self.read_code <= 0x04:
            return PDUexception(self.dev_id, self.function_code, ExcCodes.ILLEGAL_VALUE)
        self.information = DeviceInformationFactory.get(
            self.control, self.read_code, self.object_id
        )
        if self.read_code == DeviceInformation.SPECIFIC and (
            0x07 <= self.object_id < 0x80 or not self.information.get(self.object_id)
        ):
            return PDUexception(
                self.dev_id, self.function_code, ExcCodes.ILLEGAL_ADDRESS
            )
        self.is_request = False
        return self
