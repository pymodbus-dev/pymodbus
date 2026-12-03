"""Modbus RTU frame implementation."""

from __future__ import annotations

from ..exceptions import ModbusIOException
from ..logging import Log
from ..pdu import ModbusPDU
from .base import FramerBase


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

    this means decoding is always exactly 1 frame (request)

    this means decoding is always exactly 1 frame request, however some requests
    will be for unknown devices, which must be ignored together with the
    response from the unknown device.

    Recovery from bad cabling and unstable USB etc is important,
    the following scenarios is possible:

        - garble data before frame (extra data preceding)
        - garble data in frame (wrong CRC)
        - garble data after frame (extra data after correct frame)

    decoding assumes the frame is sound, and if not enters a hunting mode.

    .. Danger:: framerRTU only offer limited support for running the server in parallel with other devices.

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

    def decode(self, data: bytes) -> tuple[int, int, int, bytes]:
        """Decode ADU."""
        data_len = len(data)
        for used_len in range(data_len):
            if data_len - used_len < self.MIN_SIZE:
                Log.debug("Short frame: {} wait for more data", data, ":hex")
                return 0, 0, 0, self.EMPTY
            dev_id = int(data[used_len])
            try:
                size = self.decoder.calculateRtuFrameSize(data[used_len:])
            except IndexError:
                Log.debug("Frame - byte count not received, wait for more data")
                return 0, dev_id, 0, self.EMPTY
            if not size:
                continue
            if data_len < used_len + size:
                Log.debug("Frame - not ready")
                return 0, dev_id, 0, self.EMPTY
            crc_start = used_len + size - 2
            crc = data[crc_start : crc_start + 2]
            crc_val = (int(crc[0]) << 8) + int(crc[1])
            if not FramerRTU.check_CRC(data[used_len:crc_start], crc_val):
                Log.debug("Frame CRC check failed, possible garbage")
                return data_len, 0, 0, self.EMPTY
            return used_len + size, dev_id, 0, data[used_len + 1 : crc_start]
        return 0, 0, 0, self.EMPTY

    def handleFrame(
        self, data: bytes, exp_devid: int, exp_tid: int
    ) -> tuple[int, ModbusPDU | None]:
        """Process incoming data.

        decode() returns the length of the frame, so a frame for another device
        can be skipped without losing the frame after it. Once a frame is used,
        whatever follows it is dropped (possible garbage after the frame), and
        so is what follows a skipped frame, unless it can be the start of the
        expected frame.
        """
        try:
            used_len, pdu = super().handleFrame(data, exp_devid, exp_tid)
        except ModbusIOException as exc:
            exc.used_len = len(data)
            raise
        if pdu:
            return len(data), pdu
        if exp_devid and 0 < used_len < len(data) and data[used_len] != exp_devid:
            return len(data), None
        return used_len, None

    def encode(self, payload: bytes, device_id: int, _tid: int) -> bytes:
        """Encode ADU."""
        frame = device_id.to_bytes(1, "big") + payload
        return frame + FramerRTU.compute_CRC(frame).to_bytes(2, "big")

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
