"""Contains base classes for modbus request/response/error packets."""

from __future__ import annotations

import struct
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, TypeAlias

from ..constants import MAX_TRANSACTION_ID, ExcCodes
from ..exceptions import ModbusException, ModbusIOException
from .device import ModbusControlBlock


StoreGet: TypeAlias = Callable[
    [int, int, int, int], Awaitable[list[int] | list[bool] | ExcCodes]
]
StoreSet: TypeAlias = Callable[
    [int, int, int, Sequence[int] | Sequence[bool]], Awaitable[ExcCodes | None]
]


class DefinePDU:
    """Define PDU with function codes."""

    pdu_table: dict[int, type[ModbusPdu]] = {}
    pdu_sub_table: dict[int, dict[int, type[ModbusPdu]]] = {}

    @classmethod
    def lookupPduClass(cls, data: bytes) -> type[ModbusPdu] | None:
        """Use `function_code` to determine the class of the PDU."""
        if (data_len := len(data)) < 2:
            return None
        if (func_code := int(data[1])) > 0x80:
            return PDUexception
        if not (pdu := cls.pdu_table.get(func_code, None)):
            return None
        if data_len == 2 or (sub_func_code := pdu.decode_sub_function_code(data)) < 0:
            return pdu
        return cls.pdu_sub_table[func_code].get(sub_func_code, None)

    @classmethod
    def add(cls, pdu: type[ModbusPdu]) -> type[ModbusPdu]:
        """Add pdu class to function table."""
        cls.pdu_table[pdu.function_code] = pdu
        if pdu.sub_function_code >= 0:
            if pdu.function_code not in cls.pdu_sub_table:
                cls.pdu_sub_table[pdu.function_code] = {}
            cls.pdu_sub_table[pdu.function_code][pdu.sub_function_code] = pdu
        return pdu


class ModbusPdu:  # pylint: disable=too-many-instance-attributes
    """Base class for all Modbus messages."""

    function_code: int = -1
    sub_function_code: int = -1
    MAX_COUNT: int = 10000

    def __init__(
        self,
        is_request: bool,
        dev_id: int,
        transaction_id: int = 0,
    ) -> None:
        """Initialize the base data for a modbus request."""
        self.is_request: bool = is_request
        self.dev_id: int = dev_id
        self.transaction_id: int = transaction_id
        self.registers: Sequence[int]
        self.bits: Sequence[bool]
        self.address: int
        self.count: int
        self.control: ModbusControlBlock
        self.exception: int
        self.message: bytes
        self.getclear: bytes
        self.read_code: int
        self.object_id: int
        self.information: dict[int, Any]
        self.number_of_objects: int
        self.conformity: int
        self.next_object_id: int
        self.more_follows: int
        self.status: int
        self.message_count: int
        self.event_count: int
        self.events: list[int]
        self.identifier: bytes
        self.records: list[FileRecord] | None
        self.values: list[int]
        self.exception_code: int

        if not 0 <= self.dev_id <= 255:
            self.raiseExp(f"Invalid device id({self.dev_id})")
        if not 0 <= self.transaction_id <= MAX_TRANSACTION_ID:
            self.raiseExp(f"Invalid transaction id({self.transaction_id})")

    def raiseExp(self, error: str) -> None:
        """Raise exception, with known data."""
        raise ModbusIOException(
            error,
            dev_id=self.dev_id,
            function_code=self.function_code,
            transaction_id=self.transaction_id,
        )

    def respondExp(self, exc_code: ExcCodes) -> PDUexception:
        """Build exception response."""
        return PDUexception(
            self.dev_id,
            self.function_code,
            exc_code,
            transaction_id=self.transaction_id,
        )

    def isError(self) -> bool:
        """Check if the error is a success or failure."""
        return False

    def __str__(self) -> str:
        """Build representation of pdu."""
        x_type = "request" if self.is_request else "response"
        return (
            f"{self.__class__.__name__}-{x_type} "
            f"(dev_id={self.dev_id}, function_code={self.function_code}, transaction_id={self.transaction_id})"
        )

    @classmethod
    def decode_sub_function_code(cls, data: bytes) -> int:
        """Decode sub function code."""
        _ = data
        return -1

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        _ = data, is_request
        return 2

    def store_write_allowed(self) -> bool:
        """Say whether the request may write to the store.

        A device in listen only mode answers nothing and accepts nothing, so a
        write must not reach the datastore. The block is asked here, at the
        request, rather than by the handler, so a PDU this code has never seen
        gets the same protection.
        """
        return self.control is None or not self.control.ListenOnly

    def preamble(self) -> bytes:
        """Encode the message."""
        return struct.pack(">BB", self.dev_id, self.function_code)

    def to_bytes(self) -> bytes:
        """Encode the message."""
        return b""

    def from_bytes(self, data: bytes) -> str | None:
        """Decode message."""
        self.dev_id, self.function_code = struct.unpack(">BB", data[:2])

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get/Set values from datastore."""
        _ = v_get, v_set
        return self.respondExp(ExcCodes.DEVICE_BUSY)


class PDUexception(ModbusPdu):
    """Base class for a modbus exception PDU."""

    def __init__(
        self,
        dev_id: int,
        function_code: int,
        exception_code: int,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        super().__init__(False, dev_id, **kwargs)
        self.function_code = function_code | 0x80
        self.exception_code = exception_code

    def isError(self) -> bool:
        """Check if the error is a success or failure."""
        return True

    def __str__(self) -> str:
        """Build representation of pdu."""
        return super().__str__() + f", exception_code={self.exception_code}"

    @classmethod
    def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
        """Calculate the size of a PDU."""
        _ = is_request
        if len(data) < 3:
            return 0
        return 3

    def to_bytes(self) -> bytes:
        """Encode the message."""
        return self.preamble() + struct.pack(">B", self.exception_code)

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        self.function_code, self.exception_code = struct.unpack(">BB", data[1:])

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get from datastore."""
        return self


@dataclass
class FileRecord:
    """Represents a file record and its relevant data."""

    file_number: int = 0
    record_number: int = 0
    record_data: bytes = b""
    record_length: int = 0

    def __post_init__(self) -> None:
        """Initialize a new instance."""
        if self.record_data:
            if self.record_length:
                raise ModbusException("Use either record_data= or record_length=")
            self.record_length = len(self.record_data)
        if self.record_length % 2:
            raise ModbusException("length of record_data must be a multiple of 2")
        self.record_length //= 2
