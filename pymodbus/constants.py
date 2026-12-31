"""Constants For Modbus Server/Client.

This is the single location for storing default
values for the servers and clients.
"""

from __future__ import annotations

import enum


__all__ = [
    "ModbusException",
    "ModbusIOException",
]


class ModbusException(Exception):
    """Base modbus exception."""

    #: Category shown as "[category]" in front of the message, set by subclasses.
    category: str = ""

    def __init__(self, string: str = "") -> None:
        """Initialize the exception.

        :param string: The message to append to the error
        """
        if self.category:
            string = f"[{self.category}] {string}"
        self.string = string
        super().__init__(string)

    def __str__(self) -> str:
        """Return string representation."""
        return f"Modbus Error: {self.string}"

    def isError(self) -> bool:
        """Error"""
        return True


class ModbusIOException(ModbusException):
    """Error resulting from data i/o."""

    category = "Input/Output"

    def __init__(
        self,
        string: str = "",
        function_code: int | None = None,
        *,
        transaction_id: int = 0,
        dev_id: int = 0,
        used_len: int = 0,
    ) -> None:
        """Initialize the exception.

        :param string: The message to append to the error
        :param function_code: Optional function code associated with the error
        :param transaction_id: Optional framing transaction id (e.g. MBAP TID)
        :param dev_id: Optional framing device / unit id
        """
        self.fcode = (
            0x80
            if not function_code
            else function_code + 0x80
            if function_code < 0x80
            else function_code
        )
        self.transaction_id = transaction_id
        self.dev_id = dev_id
        self.used_len = used_len
        super().__init__(string)
        self.message = self.string


INTERNAL_ERROR = "Pymodbus internal error"
MAX_TRANSACTION_ID = 65535


class ModbusStatus(enum.IntEnum):
    """These represent various status codes in the modbus protocol.

    .. attribute:: WAITING

       This indicates that a modbus device is currently
       waiting for a given request to finish some running task.

    .. attribute:: READY

       This indicates that a modbus device is currently
       free to perform the next request task.

    .. attribute:: ON

       This indicates that the given modbus entity is on

    .. attribute:: OFF

       This indicates that the given modbus entity is off
    """

    WAITING = 0xFFFF
    READY = 0x0000
    ON = 0xFF00
    OFF = 0x0000


class ExcCodes(enum.IntEnum):
    """Represents the allowed exception codes."""

    ILLEGAL_FUNCTION = 0x01
    ILLEGAL_ADDRESS = 0x02
    ILLEGAL_VALUE = 0x03
    DEVICE_FAILURE = 0x04
    ACKNOWLEDGE = 0x05
    DEVICE_BUSY = 0x06
    NEGATIVE_ACKNOWLEDGE = 0x07
    MEMORY_PARITY_ERROR = 0x08
    GATEWAY_PATH_UNAVIABLE = 0x0A
    GATEWAY_NO_RESPONSE = 0x0B


GET_STATISTICS = b"\x00\x03"
CLEAR_STATISTICS = b"\x00\x04"


class DeviceInformation(enum.IntEnum):
    """Represents what type of device information to read.

    .. attribute:: BASIC

       This is the basic (required) device information to be returned.
       This includes VendorName, ProductCode, and MajorMinorRevision
       code.

    .. attribute:: REGULAR

       In addition to basic data objects, the device provides additional
       and optional identification and description data objects. All of
       the objects of this category are defined in the standard but their
       implementation is optional.

    .. attribute:: EXTENDED

       In addition to regular data objects, the device provides additional
       and optional identification and description private data about the
       physical device itself. All of these data are device dependent.

    .. attribute:: SPECIFIC

       Request to return a single data object.
    """

    BASIC = 0x01
    REGULAR = 0x02
    EXTENDED = 0x03
    SPECIFIC = 0x04


class MoreData(enum.IntEnum):
    """Represents the more follows condition.

    .. attribute:: NOTHING

       This indicates that no more objects are going to be returned.

    .. attribute:: KEEP_READING

       This indicates that there are more objects to be returned.
    """

    NOTHING = 0x00
    KEEP_READING = 0xFF
