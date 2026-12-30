"""Modbus Application Protocol V1.1b3 conformance table (server side).

Each row of SPEC_TABLE is one request PDU and the response PDU the
specification requires, with the section it comes from.  The request is
sent to a real ServerRequestHandler (no sockets, the transport is mocked)
with a datastore of known size behind it.

To add a row: append a SpecRow to SPEC_TABLE.
To add a function code: add its rows, and if it needs data, extend DEVICE.

Request/response are PDUs (function code + data), without device id and
without framing.  Exception responses are function code | 0x80 plus the
exception code.
"""

import asyncio
import struct
from dataclasses import dataclass
from unittest import mock

import pytest

from pymodbus import FramerType
from pymodbus.server import ModbusBaseServer
from pymodbus.simulator import DataType, SimData, SimDevice
from pymodbus.transport.transport import CommParams, CommType


# Datastore size: just large enough for the maximum quantities in the spec.
MAX_BITS = 2000
MAX_REGS = 125
HR_BASE = 0  # holding register n holds n + HR_BASE
IR_BASE = 500  # input register n holds n + IR_BASE
DEVICE_ID = 1

ILLEGAL_FUNCTION = b"\x01"
ILLEGAL_ADDRESS = b"\x02"
ILLEGAL_VALUE = b"\x03"


def _bits(fc: int, qty: int, value: int) -> bytes:
    """Response of read coils/discrete inputs, all bits = value."""
    full, rest = divmod(qty, 8)
    data = (b"\xff" if value else b"\x00") * full
    if rest:
        data += bytes([(1 << rest) - 1 if value else 0])
    return bytes([fc, len(data)]) + data


def _regs(fc: int, address: int, qty: int, base: int) -> bytes:
    """Response of read holding/input registers."""
    values = [address + i + base for i in range(qty)]
    return struct.pack(f">BB{qty}H", fc, qty * 2, *values)


def _exc(fc: int, code: bytes) -> bytes:
    """Exception response."""
    return bytes([fc | 0x80]) + code


def _write_coils(address: int, qty: int, byte_count: int | None = None) -> bytes:
    """Request write multiple coils, all bits set.

    A wrong byte count is followed by that many data bytes, so the frame
    is well formed and only the byte count disagrees with the quantity.
    """
    byte_count = (qty + 7) // 8 if byte_count is None else byte_count
    return struct.pack(">BHHB", 15, address, qty, byte_count) + b"\xff" * byte_count


def _write_regs(address: int, qty: int, byte_count: int | None = None) -> bytes:
    """Request write multiple registers, same rule for a wrong byte count."""
    byte_count = qty * 2 if byte_count is None else byte_count
    return struct.pack(">BHHB", 16, address, qty, byte_count) + b"\x00\x01" * (
        byte_count // 2
    )


@dataclass(frozen=True)
class SpecRow:
    """One line of the conformance table."""

    id: str
    section: str  # section of the Modbus Application Protocol V1.1b3
    request: bytes
    response: bytes
    xfail: str = ""  # reason, when the server does not follow the spec


def _read(fc: int, address: int, qty: int) -> bytes:
    return struct.pack(">BHH", fc, address, qty)


SPEC_TABLE = [
    # 6.1 Read Coils (all coils are set)
    SpecRow("fc01-qty1", "6.1", _read(1, 0, 1), _bits(1, 1, 1)),
    SpecRow("fc01-qty2000", "6.1", _read(1, 0, 2000), _bits(1, 2000, 1)),
    SpecRow("fc01-qty2001", "6.1", _read(1, 0, 2001), _exc(1, ILLEGAL_VALUE)),
    SpecRow("fc01-qty0", "6.1", _read(1, 0, 0), _exc(1, ILLEGAL_VALUE)),
    SpecRow("fc01-last", "6.1", _read(1, 1999, 1), _bits(1, 1, 1)),
    SpecRow("fc01-past-end", "6.1", _read(1, 1999, 2), _exc(1, ILLEGAL_ADDRESS)),
    SpecRow("fc01-bad-addr", "6.1", _read(1, 65535, 1), _exc(1, ILLEGAL_ADDRESS)),
    # 6.2 Read Discrete Inputs (all inputs are clear)
    SpecRow("fc02-qty1", "6.2", _read(2, 0, 1), _bits(2, 1, 0)),
    SpecRow("fc02-qty2000", "6.2", _read(2, 0, 2000), _bits(2, 2000, 0)),
    SpecRow("fc02-qty2001", "6.2", _read(2, 0, 2001), _exc(2, ILLEGAL_VALUE)),
    SpecRow("fc02-qty0", "6.2", _read(2, 0, 0), _exc(2, ILLEGAL_VALUE)),
    SpecRow("fc02-last", "6.2", _read(2, 1999, 1), _bits(2, 1, 0)),
    SpecRow("fc02-past-end", "6.2", _read(2, 1999, 2), _exc(2, ILLEGAL_ADDRESS)),
    SpecRow("fc02-bad-addr", "6.2", _read(2, 65535, 1), _exc(2, ILLEGAL_ADDRESS)),
    # 6.3 Read Holding Registers (register n holds n + HR_BASE)
    SpecRow("fc03-qty1", "6.3", _read(3, 0, 1), _regs(3, 0, 1, HR_BASE)),
    SpecRow("fc03-qty125", "6.3", _read(3, 0, 125), _regs(3, 0, 125, HR_BASE)),
    SpecRow("fc03-qty126", "6.3", _read(3, 0, 126), _exc(3, ILLEGAL_VALUE)),
    SpecRow("fc03-qty0", "6.3", _read(3, 0, 0), _exc(3, ILLEGAL_VALUE)),
    SpecRow("fc03-last", "6.3", _read(3, 124, 1), _regs(3, 124, 1, HR_BASE)),
    SpecRow("fc03-past-end", "6.3", _read(3, 124, 2), _exc(3, ILLEGAL_ADDRESS)),
    SpecRow("fc03-bad-addr", "6.3", _read(3, 65535, 1), _exc(3, ILLEGAL_ADDRESS)),
    # 6.4 Read Input Registers (register n holds n + IR_BASE)
    SpecRow("fc04-qty1", "6.4", _read(4, 0, 1), _regs(4, 0, 1, IR_BASE)),
    SpecRow("fc04-qty125", "6.4", _read(4, 0, 125), _regs(4, 0, 125, IR_BASE)),
    SpecRow("fc04-qty126", "6.4", _read(4, 0, 126), _exc(4, ILLEGAL_VALUE)),
    SpecRow("fc04-qty0", "6.4", _read(4, 0, 0), _exc(4, ILLEGAL_VALUE)),
    SpecRow("fc04-last", "6.4", _read(4, 124, 1), _regs(4, 124, 1, IR_BASE)),
    SpecRow("fc04-past-end", "6.4", _read(4, 124, 2), _exc(4, ILLEGAL_ADDRESS)),
    SpecRow("fc04-bad-addr", "6.4", _read(4, 65535, 1), _exc(4, ILLEGAL_ADDRESS)),
    # 6.5 Write Single Coil (value 0xFF00 = ON, 0x0000 = OFF, else illegal)
    SpecRow("fc05-on", "6.5", bytes.fromhex("050000ff00"), bytes.fromhex("050000ff00")),
    SpecRow(
        "fc05-off", "6.5", bytes.fromhex("0500010000"), bytes.fromhex("0500010000")
    ),
    SpecRow(
        "fc05-last", "6.5", bytes.fromhex("0507cfff00"), bytes.fromhex("0507cfff00")
    ),
    SpecRow(
        "fc05-value-0x0001", "6.5", bytes.fromhex("0500000001"), _exc(5, ILLEGAL_VALUE)
    ),
    SpecRow(
        "fc05-value-0xff01", "6.5", bytes.fromhex("050000ff01"), _exc(5, ILLEGAL_VALUE)
    ),
    SpecRow(
        "fc05-value-0xffff", "6.5", bytes.fromhex("050000ffff"), _exc(5, ILLEGAL_VALUE)
    ),
    SpecRow(
        "fc05-bad-addr", "6.5", bytes.fromhex("0507d0ff00"), _exc(5, ILLEGAL_ADDRESS)
    ),
    # 6.6 Write Single Register (any 16 bit value)
    SpecRow(
        "fc06-value", "6.6", bytes.fromhex("0600011234"), bytes.fromhex("0600011234")
    ),
    SpecRow(
        "fc06-max", "6.6", bytes.fromhex("060002ffff"), bytes.fromhex("060002ffff")
    ),
    SpecRow(
        "fc06-last", "6.6", bytes.fromhex("06007c0001"), bytes.fromhex("06007c0001")
    ),
    SpecRow(
        "fc06-bad-addr", "6.6", bytes.fromhex("06007d0001"), _exc(6, ILLEGAL_ADDRESS)
    ),
    # 6.11 Write Multiple Coils (1..1968)
    SpecRow("fc15-qty1", "6.11", _write_coils(0, 1), struct.pack(">BHH", 15, 0, 1)),
    SpecRow(
        "fc15-qty1968", "6.11", _write_coils(0, 1968), struct.pack(">BHH", 15, 0, 1968)
    ),
    SpecRow("fc15-qty1969", "6.11", _write_coils(0, 1969), _exc(15, ILLEGAL_VALUE)),
    SpecRow("fc15-qty0", "6.11", _write_coils(0, 0), _exc(15, ILLEGAL_VALUE)),
    SpecRow("fc15-past-end", "6.11", _write_coils(1999, 2), _exc(15, ILLEGAL_ADDRESS)),
    SpecRow("fc15-bad-addr", "6.11", _write_coils(65535, 1), _exc(15, ILLEGAL_ADDRESS)),
    SpecRow(
        "fc15-bytecount-low",
        "6.11",
        _write_coils(0, 16, byte_count=1),
        _exc(15, ILLEGAL_VALUE),
    ),
    SpecRow(
        "fc15-bytecount-high",
        "6.11",
        _write_coils(0, 8, byte_count=2),
        _exc(15, ILLEGAL_VALUE),
    ),
    # 6.12 Write Multiple Registers (1..123)
    SpecRow("fc16-qty1", "6.12", _write_regs(0, 1), struct.pack(">BHH", 16, 0, 1)),
    SpecRow(
        "fc16-qty123", "6.12", _write_regs(0, 123), struct.pack(">BHH", 16, 0, 123)
    ),
    SpecRow("fc16-qty124", "6.12", _write_regs(0, 124), _exc(16, ILLEGAL_VALUE)),
    SpecRow("fc16-qty0", "6.12", _write_regs(0, 0), _exc(16, ILLEGAL_VALUE)),
    SpecRow("fc16-past-end", "6.12", _write_regs(124, 2), _exc(16, ILLEGAL_ADDRESS)),
    SpecRow("fc16-bad-addr", "6.12", _write_regs(65535, 1), _exc(16, ILLEGAL_ADDRESS)),
    SpecRow(
        "fc16-bytecount-low",
        "6.12",
        _write_regs(0, 2, byte_count=2),
        _exc(16, ILLEGAL_VALUE),
    ),
    SpecRow(
        "fc16-bytecount-high",
        "6.12",
        _write_regs(0, 2, byte_count=6),
        _exc(16, ILLEGAL_VALUE),
    ),
    # 6.14 Read File Record (reference type must be 6 in every sub-request)
    SpecRow(
        "fc20-bad-reference",
        "6.14",
        bytes.fromhex("1407 05000400010002"),
        _exc(20, ILLEGAL_ADDRESS),
    ),
    SpecRow(
        "fc20-bad-reference-2nd",
        "6.14",
        bytes.fromhex("140e 06000400010002 07000300090002"),
        _exc(20, ILLEGAL_ADDRESS),
    ),
    # 6.15 Write File Record (reference type must be 6 in every sub-request)
    SpecRow(
        "fc21-ok",
        "6.15",
        bytes.fromhex("150d 06000400070003 06af04be100d"),
        bytes.fromhex("150d 06000400070003 06af04be100d"),
    ),
    SpecRow(
        "fc21-bad-reference",
        "6.15",
        bytes.fromhex("150d 05000400070003 06af04be100d"),
        _exc(21, ILLEGAL_ADDRESS),
    ),
    SpecRow(
        "fc21-bad-reference-2nd",
        "6.15",
        bytes.fromhex("1512 06000400070001 06af 07000300090001 1234"),
        _exc(21, ILLEGAL_ADDRESS),
    ),
    # 5 Function code not supported (0x09 is not a defined function code)
    SpecRow(
        "fc09-unknown", "7", bytes.fromhex("0900000001"), _exc(9, ILLEGAL_FUNCTION)
    ),
]


DEVICE = SimDevice(
    DEVICE_ID,
    (
        [SimData(0, count=MAX_BITS, values=True, datatype=DataType.BITS)],
        [SimData(0, count=MAX_BITS, values=False, datatype=DataType.BITS)],
        [
            SimData(
                0,
                values=[i + HR_BASE for i in range(MAX_REGS)],
                datatype=DataType.REGISTERS,
            )
        ],
        [
            SimData(
                0,
                values=[i + IR_BASE for i in range(MAX_REGS)],
                datatype=DataType.REGISTERS,
            )
        ],
    ),
)


def _params() -> list:
    """Turn SPEC_TABLE into pytest parameters."""
    return [
        pytest.param(
            row,
            id=row.id,
            marks=(
                [pytest.mark.xfail(strict=True, reason=row.xfail)] if row.xfail else []
            ),
        )
        for row in SPEC_TABLE
    ]


class TestSpecTable:
    """Run the conformance table against the server request handling."""

    @pytest.fixture
    async def handler(self):
        """Server request handler, with the transport mocked."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            DEVICE,
            False,
            False,
            FramerType.SOCKET,
            None,
            None,
            None,
        )
        conn = server.callback_new_connection()
        conn.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        return conn

    def test_ids_are_unique(self):
        """Test that the table has no duplicate ids."""
        ids = [row.id for row in SPEC_TABLE]
        assert len(ids) == len(set(ids))

    @pytest.mark.parametrize("row", _params())
    async def test_spec(self, handler, row):
        """Test request gives the response required by the spec."""
        # MBAP header: transaction id, protocol id, length, device id.
        frame = (
            struct.pack(">HHHB", 1, 0, len(row.request) + 1, DEVICE_ID) + row.request
        )
        assert len(frame) == handler.callback_data(frame, None)
        async with asyncio.timeout(5):
            while not handler.pdu_send.called:
                await asyncio.sleep(0.001)
        handler.pdu_send.assert_called_once()
        response = handler.pdu_send.call_args.args[0]
        assert response.dev_id == DEVICE_ID
        # to_bytes() starts with the device id, the spec PDU follows.
        assert response.to_bytes()[1:] == row.response
