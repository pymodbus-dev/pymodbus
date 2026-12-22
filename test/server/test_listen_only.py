"""FC8/04 Force Listen Only Mode must silence the device (#3197).

The Modbus Application Protocol spec, 6.8, sub-function 04: a device that
receives Force Listen Only Mode answers nothing, neither to that request nor to
the requests that follow, until it is restarted. The server used to answer the
FC8/04 request and keep serving everything after it.

The silence is asserted on the wire with a raw socket: the client raises
ModbusIOException on replies it cannot match, so a client-side exception is not
evidence that the server stayed quiet.
"""

import asyncio

import pytest

from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.server import StartAsyncTcpServer


PORT = 5099


def _frame(device_id: int, pdu: bytes) -> bytes:
    """MBAP header for one request with the given PDU."""
    return (
        b"\x00\x01\x00\x00"
        + (len(pdu) + 1).to_bytes(2, "big")
        + bytes([device_id])
        + pdu
    )


READ_ONE_REGISTER = b"\x03\x00\x00\x00\x01"
FORCE_LISTEN_ONLY = b"\x08\x00\x04\x00\x00"
RESTART_AND_CLEAR = b"\x08\x00\x01\xff\x00"
ILLEGAL_FUNCTION = b"\x64"
TRUNCATED_READ = b"\x03\x00"


def _context() -> ModbusServerContext:
    store = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * 10))
    return ModbusServerContext(devices={1: store}, single=False)


async def _silent(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, pdu: bytes
) -> bool:
    """Send one request and report whether nothing came back."""
    writer.write(_frame(1, pdu))
    await writer.drain()
    try:
        await asyncio.wait_for(reader.read(256), timeout=0.5)
    except TimeoutError:
        return True
    return False


@pytest.mark.asyncio
async def test_force_listen_only_silences_the_device():
    """FC8/04 gets no answer, and the reads after it get none either."""
    server = asyncio.create_task(
        StartAsyncTcpServer(context=_context(), address=("127.0.0.1", PORT))
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
    try:
        assert not await _silent(reader, writer, READ_ONE_REGISTER)
        assert await _silent(reader, writer, FORCE_LISTEN_ONLY)
        assert await _silent(reader, writer, READ_ONE_REGISTER)
        assert await _silent(reader, writer, ILLEGAL_FUNCTION)
        assert await _silent(reader, writer, TRUNCATED_READ)
    finally:
        writer.close()
        server.cancel()


@pytest.mark.asyncio
async def test_restart_communications_option_ends_listen_only():
    """FC8/01 is the one request a silent device still runs (6.8)."""
    server = asyncio.create_task(
        StartAsyncTcpServer(context=_context(), address=("127.0.0.1", PORT + 1))
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 1)
    try:
        assert await _silent(reader, writer, FORCE_LISTEN_ONLY)
        # The device is silent, so FC8/01 gets no answer either, but it runs
        # and brings the port back.
        assert await _silent(reader, writer, RESTART_AND_CLEAR)
        assert not await _silent(reader, writer, READ_ONE_REGISTER)
    finally:
        writer.close()
        server.cancel()


@pytest.mark.asyncio
async def test_unknown_device_is_answered_because_it_cannot_be_silent():
    """An unknown device id has no control block, so its error reply goes out."""
    server = asyncio.create_task(
        StartAsyncTcpServer(context=_context(), address=("127.0.0.1", PORT + 2))
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 2)
    try:
        writer.write(_frame(99, ILLEGAL_FUNCTION))
        await writer.drain()
        reply = await asyncio.wait_for(reader.read(256), timeout=1.0)
        assert reply[7] == 0xE4, "ILLEGAL FUNCTION response expected"
    finally:
        writer.close()
        server.cancel()


def test_control_block_is_per_device_on_the_legacy_context():
    """The counters and ListenOnly live in the device's own block."""
    context = _context()
    block = context.getMCB(1)
    assert context.getMCB(1) is block
    block.ListenOnly = True
    assert context.getMCB(1).ListenOnly
    block.Counter.BusMessage += 1
    assert context.getMCB(1).Counter.BusMessage == 1
