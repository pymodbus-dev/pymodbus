"""ModbusMessage layer.

is extending ModbusProtocol to handle receiving and sending of messsagees.

ModbusMessage provides a unified interface to send/receive Modbus requests/responses.
"""

from __future__ import annotations

from binascii import a2b_hex, b2a_hex

from ..logging import Log
from .base import FramerBase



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
    END = b"\r\n"
    MIN_SIZE = 8
    MAX_SIZE = 516

    def _get_end(self, device_id: int = 0) -> bytes:
        """Return the configured end-of-frame delimiter for a device."""
        return b"\r" + self.control._getDelimiter(device_id)

    @property
    def end(self) -> bytes:
        """Return the configured end-of-frame delimiter (default device)."""
        return self._get_end(0)
    def decode(self, data: bytes) -> tuple[int, int, int, bytes]:
        """Decode ADU."""
        used_len = 0
        data_len = len(data)
        # Use default delimiter for initial frame detection
        end_marker = self.end
        while True:
            if data_len - used_len < self.MIN_SIZE:
                Log.debug("Short frame: {} wait for more data", data, ":hex")
                return used_len, 0, 0, self.EMPTY
            buffer = data[used_len:]
            if buffer[0:1] != self.START:
                if (i := buffer.find(self.START)) == -1:
                    Log.debug("No frame start in data: {}, wait for data", data, ":hex")
                    return data_len, 0, 0, self.EMPTY
                used_len += i
                continue
            if (end := buffer.find(end_marker)) == -1:
                # Try with other possible delimiters if default didn't work
                # This handles device-specific delimiters
                for test_dev_id in range(256):
                    test_end = self._get_end(test_dev_id)
                    if test_end != end_marker and buffer.find(test_end) != -1:
                        end_marker = test_end
                        end = buffer.find(end_marker)
                        break
                if end == -1:
                    Log.debug("Incomplete frame: {} wait for more data", data, ":hex")
                    return used_len, 0, 0, self.EMPTY
            if (restart := buffer.find(self.START, 1, end)) != -1:
                Log.debug("Frame restarted before end: {} skipping", data, ":hex")
                used_len += restart
                continue
            used_len += end + len(end_marker)
            try:
                dev_id = int(buffer[1:3], 16)
                lrc = int(buffer[end - 2 : end], 16)
                msg = a2b_hex(buffer[1 : end - 2])
            except ValueError:
                Log.debug("Frame cannot be converted to hex: {} skipping", data, ":hex")
                continue
            if not self.check_LRC(msg, lrc):
                Log.debug("LRC wrong in frame: {} skipping", data, ":hex")
                continue
            return used_len, dev_id, 0, msg

    def encode(self, payload: bytes, _tid: int) -> bytes:
        """Encode ADU."""
        # Note: we need the device_id from the payload to use device-specific delimiter
        # The payload includes the device ID at position 0 (after the function code)
        # But the FramerBase.buildFrame doesn't pass device_id to encode.
        # For backward compatibility, we use default device (0) for encoding.
        # The device-specific delimiter will be applied during decode.
        checksum = self.compute_LRC(payload)
        frame = (
            self.START + b2a_hex(payload) + f"{checksum:02x}".encode() + self.end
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
