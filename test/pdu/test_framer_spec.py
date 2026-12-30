"""Modbus serial line framer conformance table (RTU and ASCII).

The rows are the ones of test/pdu/test_spec.py (SPEC_TABLE), every request
and every response, so the framers are checked against the same function
codes, sizes and exception responses as the server.

The frames are built here, byte by byte, from the Modbus over Serial Line
V1.02 specification:

    RTU:   <device id> <PDU> <CRC16, low byte first>
    ASCII: ':' <hex of <device id> <PDU> <LRC>> CR LF

The CRC and the LRC are computed with the functions of the framers, the rest
is independent of the code under test.  Because of that, the CRC and the LRC
are also checked against published frames (the CRC example of the V1.02
specification and a read holding registers frame), which is what catches a
wrong CRC or LRC function.

Per row and framer:
  - decoding the frame gives the PDU, and consumes exactly the frame,
  - encoding that PDU gives exactly the frame,
  - a frame cut in 2 chunks waits for the rest, at every cut,
  - 2 frames in one buffer are decoded one after the other.

To add a row: add it to SPEC_TABLE in test/pdu/test_spec.py.
A row where a framer does not follow the spec is marked in FRAMER_XFAIL.
Garbage before or inside a frame is not covered, the spec does not define it.
"""

import pytest

from pymodbus.pdu import FramerAscii, FramerRTU
from test.pdu.test_spec import DEVICE_ID, SPEC_TABLE


# Rows that are not a framing question: the PDU is malformed on purpose
# (byte count does not match the quantity), or the function code is not
# defined, so no size can be calculated and no frame exists.
NOT_FRAMEABLE = {
    "fc09-unknown",
    "fc15-bytecount-low",
    "fc15-bytecount-high",
    "fc16-bytecount-low",
    "fc16-bytecount-high",
}

# Requests the PDU does not hand back as they were: decoding rejects the
# value (quantity or coil value out of range, so the server answers with the
# exception), the unused bits of the last coil byte are not kept, or the
# reference type of a file record is not 6.  The framing of these is still
# checked (size, device id), the PDU bytes are not.
PDU_NOT_KEPT = {
    # value rejected by the decoding
    "fc01-qty2001",
    "fc01-qty0",
    "fc02-qty2001",
    "fc02-qty0",
    "fc03-qty126",
    "fc03-qty0",
    "fc04-qty126",
    "fc04-qty0",
    "fc05-value-0x0001",
    "fc05-value-0xff01",
    "fc05-value-0xffff",
    "fc15-qty1969",
    "fc15-qty0",
    "fc16-qty124",
    "fc16-qty0",
    # reference type is not 6, it is not stored in the record
    "fc20-bad-reference",
    "fc20-bad-reference-2nd",
    "fc21-bad-reference",
    "fc21-bad-reference-2nd",
    # unused bits of the last coil byte are cleared
    "fc15-qty1",
    "fc15-past-end",
    "fc15-bad-addr",
}

# test id (e.g. "rtu-fc03-qty125-rsp") -> reason, where the framer does not follow the spec.
FRAMER_XFAIL: dict[str, str] = {}


def rtu_frame(pdu: bytes) -> bytes:
    """RTU ADU: device id, PDU, CRC with the low byte first."""
    adu = bytes([DEVICE_ID]) + pdu
    return adu + FramerRTU.compute_CRC(adu).to_bytes(2, "big")


def ascii_frame(pdu: bytes) -> bytes:
    """ASCII ADU: ':', upper case hex of device id, PDU and LRC, CR LF."""
    adu = bytes([DEVICE_ID]) + pdu
    return (
        b":"
        + (adu + bytes([FramerAscii.compute_LRC(adu)])).hex().upper().encode()
        + b"\r\n"
    )


FRAMER_CLASS = {"rtu": FramerRTU, "ascii": FramerAscii}
BUILD_FRAME = {"rtu": rtu_frame, "ascii": ascii_frame}


def _params() -> list:
    """Every frameable request and response of SPEC_TABLE, for both framers."""
    params = []
    for name in FRAMER_CLASS:
        for row in SPEC_TABLE:
            if row.id in NOT_FRAMEABLE:
                continue
            for direction, pdu in (("req", row.request), ("rsp", row.response)):
                keep = direction == "rsp" or row.id not in PDU_NOT_KEPT
                reason = FRAMER_XFAIL.get(f"{name}-{row.id}-{direction}", "")
                params.append(
                    pytest.param(
                        name,
                        direction,
                        pdu,
                        keep,
                        id=f"{name}-{row.id}-{direction}",
                        marks=[pytest.mark.xfail(strict=True, reason=reason)]
                        if reason
                        else [],
                    )
                )
    return params


def _framer(name: str, direction: str):
    """Framer for the receiving side: a server decodes requests."""
    return FRAMER_CLASS[name](direction == "req", None)


class TestFramerSpec:
    """Run the conformance table against the RTU and ASCII framers."""

    def test_ids_are_frameable(self):
        """Test NOT_FRAMEABLE and FRAMER_XFAIL only name rows that exist."""
        ids = {row.id for row in SPEC_TABLE}
        assert ids >= NOT_FRAMEABLE
        assert ids >= PDU_NOT_KEPT
        assert {p.id for p in _params()} >= set(FRAMER_XFAIL)

    def test_crc_spec_example(self):
        """Test the CRC example of the V1.02 spec: 02 07 gives 41 12, low byte first."""
        assert FramerRTU.compute_CRC(b"\x02\x07").to_bytes(2, "big") == b"\x41\x12"

    def test_crc_published_frame(self):
        """Test the CRC against a published frame (read holding register 0, qty 1)."""
        assert rtu_frame(bytes.fromhex("0300000001")) == bytes.fromhex(
            "010300000001840a"
        )

    def test_lrc_published_frame(self):
        """Test the LRC against a published frame (read holding register 0, qty 1)."""
        assert ascii_frame(bytes.fromhex("0300000001")) == b":010300000001FB\r\n"

    @pytest.mark.parametrize(("name", "direction", "pdu", "keep"), _params())
    def test_frame(self, name, direction, pdu, keep):
        """Test decode, encode, a frame in 2 chunks and 2 frames in one buffer."""
        frame = BUILD_FRAME[name](pdu)
        size = len(frame)
        framer = _framer(name, direction)

        # decode, then encode
        used_len, result = framer.handleFrame(frame, 0, 0)
        assert used_len == size
        assert result
        assert result.dev_id == DEVICE_ID
        if keep:
            # to_bytes() starts with the device id, the spec PDU follows.
            assert result.to_bytes()[1:] == pdu
            assert framer.buildFrame(result) == frame

        # 2 chunks: all cuts of a short frame, of a long one header, middle and end.
        cuts = {*range(1, min(size, 10)), size // 2, *range(max(1, size - 4), size)}
        for cut in sorted(cuts):
            chunk1, chunk2 = frame[:cut], frame[cut:]
            used_len, result = framer.handleFrame(chunk1, 0, 0)
            assert not result, f"cut {cut}"
            assert not used_len, f"cut {cut}"
            used_len, result = framer.handleFrame(chunk1 + chunk2, 0, 0)
            assert used_len == size, f"cut {cut}"
            assert result, f"cut {cut}"

        # 2 frames in one buffer: one after the other
        data = frame + frame
        for count in range(2):
            used_len, result = framer.handleFrame(data, 0, 0)
            assert used_len == size, f"frame {count}"
            assert result, f"frame {count}"
            assert not keep or result.to_bytes()[1:] == pdu, f"frame {count}"
            data = data[used_len:]
        assert not data
