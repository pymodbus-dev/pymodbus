"""Framer implementations.

The implementation is responsible for encoding/decoding requests/responses.

According to the selected type of modbus frame a prefix/suffix is added/removed
"""

from __future__ import annotations

from binascii import a2b_hex, b2a_hex
from collections.abc import Callable
from enum import Enum

from ..constants import ExcCodes, ModbusIOException
from ..logging import Log
from .device import ModbusControlBlock
from .pdu import DefinePDU, ModbusPdu, PDUexception
from .pdu_diag import PDUchangeAsciiInputDelimiter


class FramerType(str, Enum):
    """Type of Modbus frame."""

    ASCII = "ascii"
    RTU = "rtu"
    SOCKET = "socket"


class FramerBase:
    """Intern base."""

    EMPTY = b""
    MIN_SIZE = 0
    MAX_SIZE = 264

    def __init__(
        self,
        is_request: bool,
        get_mcb: Callable[[int], ModbusControlBlock] | None,
    ) -> None:
        """Initialize a ADU (framer) instance."""
        if get_mcb:
            self.get_mcb = get_mcb
        else:
            self.mcb = ModbusControlBlock()
            self.get_mcb = lambda x: self.mcb
        self.is_request = is_request

    def intern_decode(self, _data: bytearray) -> tuple[int, int, int, bytes]:
        """Decode ADU.

        returns:
            used_len (int) or 0 to read more
            dev_id,
            tid,
            modbus request/response (bytes)
        """
        return 0, 0, 0, self.EMPTY

    def intern_encode(self, payload: bytes, _tid: int) -> bytes:
        """Encode ADU.

        returns:
            modbus ADU (bytes)
        """
        return payload

    def next_transaction_id(self, transaction_id: int) -> int:
        """Return the transaction id to use for the next request.

        The default frame does not carry a transaction id, so this returns 0.

        :param transaction_id: transaction id of the previous request
        :returns: 0
        """
        _ = transaction_id
        return 0

    def buildFrame(self, pdu: ModbusPdu) -> bytes:
        """Create a ready to send modbus packet."""
        return self.intern_encode(pdu.to_bytes(), pdu.transaction_id)

    def handleFrame(
        self, data: bytes, exp_devid: int, exp_tid: int
    ) -> tuple[int, ModbusPdu | None]:
        """Process incoming data."""
        buffer = bytearray(data)
        used_len = 0
        while True:
            if not buffer:
                return used_len, None
            Log.debug("Processing: {}", buffer, ":hex")
            data_len, dev_id, tid, frame_data = self.intern_decode(buffer)
            used_len += data_len
            if not data_len or not frame_data:
                return used_len, None
            if (exp_devid and dev_id != exp_devid) or (
                exp_tid and tid and tid != exp_tid
            ):
                Log.error(
                    f"ERROR: expected dev_id, transaction_id={exp_devid}, {exp_tid} but got {dev_id}, {tid}, Skipping."
                )
                continue
            function_code = int(frame_data[1]) if len(frame_data) > 1 else 0
            if (
                not (pdu_class := DefinePDU.lookupPduClass(frame_data))
                or (self.is_request and pdu_class == PDUexception)
                or len(frame_data)
                != pdu_class.calculatePduSize(self.is_request, frame_data)
            ):
                raise ModbusIOException(
                    "Unknown response ",
                    function_code=function_code,
                    transaction_id=tid,
                    dev_id=dev_id,
                    used_len=used_len,
                )
            if pdu_class == PDUexception:
                pdu = PDUexception(
                    frame_data[0], frame_data[1], ExcCodes.ILLEGAL_FUNCTION
                )
            else:
                pdu = pdu_class(self.is_request, 0)
            if txt := pdu.from_bytes(frame_data):
                Log.debug(f"cannot decode PDU {pdu} reason: {txt}")
                pdu = PDUexception(0, frame_data[1], ExcCodes.ILLEGAL_VALUE)
            else:
                Log.debug(f"decoded PDU {pdu}")
            pdu.dev_id = dev_id
            pdu.transaction_id = tid
            return used_len, pdu


class FramerSocket(FramerBase):
    """Modbus Socket frame type.

    Layout::

        [         MBAP Header         ] [ Function Code] [ Data ]
        [ tid ][ pid ][ length ][ uid ]
          2b     2b     2b        1b           1b           Nb

    length = uid + function code + data
    """

    MIN_SIZE = 8

    def intern_decode(self, data: bytearray) -> tuple[int, int, int, bytes]:
        """Decode ADU."""
        if (data_len := len(data)) < self.MIN_SIZE:
            Log.debug("Very short frame (NO MBAP): {} wait for more data", data, ":hex")
            return 0, 0, 0, self.EMPTY
        tid = int.from_bytes(data[0:2], "big")
        if pid := int.from_bytes(data[2:4], "big"):
            Log.error("Invalid Modbus protocol id: {}", pid)
            data.clear()
            return data_len, 0, 0, self.EMPTY
        msg_len = int.from_bytes(data[4:6], "big") + 6
        if not self.MIN_SIZE <= msg_len <= self.MAX_SIZE:
            Log.error("Invalid Modbus length: {}", msg_len - 6)
            data.clear()
            return data_len, 0, 0, self.EMPTY
        dev_id = int(data[6])
        if data_len < msg_len:
            Log.debug("Short frame: {} wait for more data", data, ":hex")
            return 0, 0, 0, self.EMPTY
        if msg_len == 8 and data_len == 9 and not self.is_request and data[7] & 0x80:
            msg_len = 9
        frame = bytes(data[6:msg_len])
        del data[:msg_len]
        return msg_len, dev_id, tid, frame

    def next_transaction_id(self, transaction_id: int) -> int:
        """Return the transaction id to use for the next request.

        :param transaction_id: transaction id of the previous request
        :returns: transaction id 1..65000, wrapping around to 1
        """
        if transaction_id >= 65000:
            return 1
        return transaction_id + 1

    def intern_encode(self, payload: bytes, tid: int) -> bytes:
        """Encode ADU."""
        frame = (
            tid.to_bytes(2, "big")
            + b"\x00\x00"
            + len(payload).to_bytes(2, "big")
            + payload
        )
        return frame


class FramerRTU(FramerBase):
    """Modbus RTU frame type.

    Layout::

        [ Start Wait ] [Address ][ Function Code] [ Data ][ CRC ]
          3.5 chars     1b         1b               Nb      2b

    .. note::

            due to the USB converter and the OS drivers, timing cannot be quaranteed
            neither when receiving nor when sending.

    Decoding is a complicated process because the RTU frame does not have a fixed prefix
    only suffix, therefore it is necessary to decode the content of the frame to get length etc.
    There are some protocol restrictions that help with the detection.

    For client:
       - a request causes 1 response !
       - Multiple requests are NOT allowed (master controlled protocol)
       - the server will not retransmit responses

    this means decoding is always exactly 1 frame (response)

    For server (Single device)
       - only 1 request allowed (master controlled protocol)
       - the client (master) may retransmit but in larger time intervals

    this means decoding is always exactly 1 frame request.

    Recovery from bad cabling and unstable USB etc is important,
    the following scenarios is possible:

        - garble data before frame (extra data preceding)
        - garble data in frame (wrong CRC)
        - garble data after frame (extra data after correct frame)

    .. Danger:: framerRTU do NOT offer support for running the server in parallel with other devices.

    """

    MIN_SIZE = 4  # <device id><function code><crc 2 bytes>

    @classmethod
    def generate_crc16_table(cls) -> list[int]:
        """Generate a crc16 lookup table.

        .. note:: This will only be generated once
        """
        result = []
        for byte in range(256):
            crc = 0x0000
            for _ in range(8):
                if (byte ^ crc) & 0x0001:
                    crc = (crc >> 1) ^ 0xA001
                else:
                    crc >>= 1
                byte >>= 1
            result.append(crc)
        return result

    crc16_table: list[int] = [0]

    def intern_decode(self, data: bytearray) -> tuple[int, int, int, bytes]:
        """Decode ADU."""
        data_len = len(data)
        void_len = hunt_end = 0
        open_end = False
        for used_len in range(data_len):
            if data_len - used_len < self.MIN_SIZE or 0 < hunt_end < used_len:
                Log.debug("Short frame: {} wait for more data", data, ":hex")
                if open_end and data_len <= self.MAX_SIZE:
                    return 0, 0, 0, self.EMPTY
                del data[:void_len]
                return void_len, 0, 0, self.EMPTY
            dev_id = int(data[used_len])
            # PDU classes get bytes, limited to avoid copying all data for each byte.
            pdu_end = min(data_len, used_len + self.MAX_SIZE)
            if not (
                pdu_class := DefinePDU.lookupPduClass(bytes(data[used_len:pdu_end]))
            ):
                Log.error(
                    "Frame - unknown function code, skipping 1 byte to try again."
                )
                continue
            rest_len = data_len - used_len - 2
            size_end = used_len + min(rest_len, self.MAX_SIZE)
            size_data = bytes(data[used_len:size_end])
            size = pdu_class.calculatePduSize(self.is_request, size_data)
            # Some PDUs (e.g. FC8/00) size themselves from the whole data field.
            if not 0 < size < self.MAX_SIZE and size_end < data_len - 2:
                size = pdu_class.calculatePduSize(
                    self.is_request, bytes(data[used_len : data_len - 2])
                )
            if not size or data_len < used_len + size + 2:
                if void_len:
                    continue
                Log.debug(
                    "Frame - not enough bytes to calculate PDU size, wait for more data"
                )
                return 0, dev_id, 0, self.EMPTY
            crc_start = used_len + size
            crc_val = (data[crc_start] << 8) + data[crc_start + 1]
            frame = bytes(data[used_len:crc_start])
            if not FramerRTU.check_CRC(frame, crc_val):
                Log.debug("Frame CRC check failed, possible garbage")
                if not void_len:
                    # FC8/00 has no fixed length, the frame may be incomplete.
                    open_end = not pdu_class.sub_function_code
                void_len = data_len
                hunt_end = hunt_end or used_len + self.MAX_SIZE
                continue
            del data[: crc_start + 2]
            return crc_start + 2, dev_id, 0, frame
        return 0, 0, 0, self.EMPTY

    def intern_encode(self, payload: bytes, _tid: int) -> bytes:
        """Encode ADU."""
        return payload + FramerRTU.compute_CRC(payload).to_bytes(2, "big")

    @classmethod
    def check_CRC(cls, data: bytes, check: int) -> bool:
        """Check if the data matches the passed in CRC.

        :param data: The data to create a crc16 of
        :param check: The CRC to verify
        :returns: True if matched, False otherwise
        """
        return cls.compute_CRC(data) == check

    @classmethod
    def compute_CRC(cls, data: bytes) -> int:
        """Compute a crc16 on the passed in bytes.

        The difference between modbus's crc16 and a normal crc16
        is that modbus starts the crc value out at 0xffff.

        :param data: The data to create a crc16 of
        :returns: The calculated CRC
        """
        crc = 0xFFFF
        for data_byte in data:
            idx = cls.crc16_table[(crc ^ int(data_byte)) & 0xFF]
            crc = ((crc >> 8) & 0xFF) ^ idx
        swapped = ((crc << 8) & 0xFF00) | ((crc >> 8) & 0x00FF)
        return swapped


FramerRTU.crc16_table = FramerRTU.generate_crc16_table()


class FramerAscii(FramerBase):
    r"""Modbus ASCII Frame Controller.

    Layout::
        [ Start ][ Dev id ][ Function ][ Data ][ LRC ][ End ]
          1c       2c        2c          N*2c    1c     2c

        * data can be 1 - 2x252 chars
        * end is "\\r\\n" (Carriage return line feed), however the line feed
          character can be changed via a special command
        * start is ":"

    This framer is used for serial transmission.  Unlike the RTU protocol,
    the data in this framer is transferred in plain text ascii.
    """

    START = b":"
    MIN_SIZE = 8
    MAX_SIZE = 516

    def intern_decode(self, data: bytearray) -> tuple[int, int, int, bytes]:
        """Decode ADU."""
        used_len = 0
        data_len = len(data)
        while True:
            if data_len - used_len < self.MIN_SIZE:
                Log.debug("Short frame: {} wait for more data", data, ":hex")
                del data[:used_len]
                return used_len, 0, 0, self.EMPTY
            if not data.startswith(self.START, used_len):
                if (start := data.find(self.START, used_len)) == -1:
                    Log.debug("No frame start in data: {}, wait for data", data, ":hex")
                    data.clear()
                    return data_len, 0, 0, self.EMPTY
                used_len = start
                continue
            try:
                dev_id = int.from_bytes(a2b_hex(data[used_len + 1 : used_len + 3]))
            except ValueError:
                Log.debug("Frame cannot be converted to hex: {} skipping", data, ":hex")
                used_len += 1
                continue
            end_marker = b"\r" + self.get_mcb(dev_id).delimiter
            if (end := data.find(end_marker, used_len)) == -1:
                Log.debug("Incomplete frame: {} wait for more data", data, ":hex")
                del data[:used_len]
                return used_len, 0, 0, self.EMPTY
            if (restart := data.find(self.START, used_len + 1, end)) != -1:
                Log.debug("Frame restarted before end: {} skipping", data, ":hex")
                used_len = restart
                continue
            frame_start = used_len
            used_len = end + len(end_marker)
            try:
                dev_id = int(data[frame_start + 1 : frame_start + 3], 16)
                lrc = int(data[end - 2 : end], 16)
                msg = a2b_hex(data[frame_start + 1 : end - 2])
            except ValueError:
                Log.debug("Frame cannot be converted to hex: {} skipping", data, ":hex")
                continue
            if not self.check_LRC(msg, lrc):
                Log.debug("LRC wrong in frame: {} skipping", data, ":hex")
                continue
            del data[:used_len]
            return used_len, dev_id, 0, msg

    def buildFrame(self, pdu: ModbusPdu) -> bytes:
        """Create a ready to send modbus packet."""
        frame = super().buildFrame(pdu)
        if not self.is_request and isinstance(pdu, PDUchangeAsciiInputDelimiter):
            # Client: the device ends its messages with the new character
            # from now on, including the response to this request.
            pdu.sub_build_response(self.get_mcb(pdu.dev_id))
        return frame

    def intern_encode(self, payload: bytes, _tid: int) -> bytes:
        """Encode ADU."""
        checksum = self.compute_LRC(payload)
        dev_id = int(payload[0]) if payload else 0
        frame = (
            self.START
            + b2a_hex(payload)
            + f"{checksum:02x}".encode()
            + b"\r"
            + self.get_mcb(dev_id).delimiter
        ).upper()
        return frame

    @classmethod
    def compute_LRC(cls, data: bytes) -> int:
        """Use to compute the longitudinal redundancy check against a string."""
        lrc = sum(int(a) for a in data) & 0xFF
        lrc = (lrc ^ 0xFF) + 1
        return lrc & 0xFF

    @classmethod
    def check_LRC(cls, data: bytes, check: int) -> bool:
        """Check if the passed in data matches the LRC."""
        return cls.compute_LRC(data) == check


FRAMER_NAME_TO_CLASS = {
    FramerType.ASCII: FramerAscii,
    FramerType.RTU: FramerRTU,
    FramerType.SOCKET: FramerSocket,
}
