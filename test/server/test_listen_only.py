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
from contextlib import suppress

import pytest

from pymodbus.constants import ExcCodes
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.pdu.data_message import (
    PDUmaskWriteRegister,
    PDUreadHoldingRegisters,
    PDUreadWriteMultipleRegisters,
    PDUwriteMultipleCoils,
    PDUwriteMultipleRegisters,
    PDUwriteSingleCoil,
)
from pymodbus.pdu.pdu import PDUexception
from pymodbus.server import StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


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
WRITE_ONE_REGISTER = b"\x06\x00\x00\x00\x2a"
FORCE_LISTEN_ONLY = b"\x08\x00\x04\x00\x00"
RESTART_AND_CLEAR = b"\x08\x00\x01\xff\x00"
ILLEGAL_FUNCTION = b"\x64"
TRUNCATED_READ = b"\x03\x00"


def _context() -> ModbusServerContext:
    store = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * 10))
    return ModbusServerContext(devices={1: store}, single=False)


async def _reply(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, pdu: bytes
) -> bytes:
    """Send one request and return the bytes that came back, empty when none."""
    writer.write(_frame(1, pdu))
    await writer.drain()
    try:
        return await asyncio.wait_for(reader.read(256), timeout=0.5)
    except TimeoutError:
        return b""


async def _silent(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, pdu: bytes
) -> bool:
    """Send one request and report whether nothing came back."""
    return not await _reply(reader, writer, pdu)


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
async def test_a_write_is_not_applied_while_listen_only():
    """A write sent to a silent device leaves the datastore alone."""
    server = asyncio.create_task(
        StartAsyncTcpServer(context=_context(), address=("127.0.0.1", PORT + 3))
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 3)
    try:
        before = await _reply(reader, writer, READ_ONE_REGISTER)
        assert before[-2:] == b"\x00\x00", "the register starts at zero"
        assert await _silent(reader, writer, FORCE_LISTEN_ONLY)
        assert await _silent(reader, writer, WRITE_ONE_REGISTER)
        assert await _silent(reader, writer, RESTART_AND_CLEAR)
        after = await _reply(reader, writer, READ_ONE_REGISTER)
        assert after[-2:] == b"\x00\x00", "the write must not have reached the store"
    finally:
        writer.close()
        server.cancel()


@pytest.mark.asyncio
async def test_broadcast_runs_each_device_once(monkeypatch):
    """A broadcast with a device 0 in the store runs each device once."""
    calls: list[int] = []
    original = PDUreadHoldingRegisters.build_response

    async def counted(self, get_values, set_values):
        calls.append(self.dev_id)
        return await original(self, get_values, set_values)

    monkeypatch.setattr(PDUreadHoldingRegisters, "build_response", counted)
    devices = [
        SimDevice(
            0, simdata=[SimData(0, count=8, values=7, datatype=DataType.REGISTERS)]
        ),
        SimDevice(
            1, simdata=[SimData(0, count=8, values=9, datatype=DataType.REGISTERS)]
        ),
    ]
    server = asyncio.create_task(
        StartAsyncTcpServer(
            context=devices, address=("127.0.0.1", PORT + 4), broadcast_enable=True
        )
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 4)
    try:
        writer.write(_frame(0, READ_ONE_REGISTER))
        await writer.drain()
        with suppress(TimeoutError):  # a broadcast is answered by nobody
            await asyncio.wait_for(reader.read(256), timeout=0.5)
        assert sorted(calls) == [0, 1], f"each device once, got {calls}"
    finally:
        writer.close()
        server.cancel()


@pytest.mark.asyncio
async def test_a_write_in_the_same_batch_as_a_restart_does_not_reach_the_store():
    """A write that arrives with the restart still does not touch the store."""
    server = asyncio.create_task(
        StartAsyncTcpServer(context=_context(), address=("127.0.0.1", PORT + 5))
    )
    await asyncio.sleep(1.0)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 5)
    try:
        assert not await _silent(reader, writer, READ_ONE_REGISTER)
        # one segment: force listen only, write, restart
        writer.write(
            _frame(1, FORCE_LISTEN_ONLY)
            + _frame(1, WRITE_ONE_REGISTER)
            + _frame(1, RESTART_AND_CLEAR)
        )
        await writer.drain()
        await asyncio.sleep(0.5)
        after = await _reply(reader, writer, READ_ONE_REGISTER)
        assert after[-2:] == b"\x00\x00", "the write must not have reached the store"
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


class _SilentBlock:
    """The part of a device control block the store gate reads."""

    ListenOnly = True


@pytest.mark.parametrize(
    "pdu",
    [
        PDUwriteSingleCoil(True, 0, address=1, bits=[True]),
        PDUwriteMultipleCoils(True, 0, address=1, bits=[True, False]),
        PDUwriteMultipleRegisters(True, 0, address=1, registers=[1, 2]),
        PDUreadWriteMultipleRegisters(
            True, 0, address=1, write_address=1, registers=[1]
        ),
        PDUmaskWriteRegister(True, 0, address=1, and_mask=0x00FF, or_mask=0x0100),
    ],
    ids=lambda pdu: type(pdu).__name__,
)
async def test_every_write_pdu_asks_the_block_before_the_store(pdu):
    """Each write PDU refuses the write itself when the device is silent."""
    pdu.control = _SilentBlock()

    async def refuse(*args, **kwargs):
        raise AssertionError("the store must not be touched while listen only")

    result = await pdu.build_response(refuse, refuse)
    assert isinstance(result, PDUexception)
    assert result.exception_code == ExcCodes.DEVICE_FAILURE
