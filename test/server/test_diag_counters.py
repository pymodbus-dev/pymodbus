"""Server diagnostic counters and communication event log (#3201)."""

import asyncio

import pytest

from pymodbus import ExcCodes, ModbusControlBlock, ModbusIOException
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.pdu import (
    PDUexception,
    PDUreadHoldingRegisters,
    PDUreturnBusExceptionErrorCount,
    PDUreturnBusMessageCount,
    PDUreturnDeviceMessageCount,
    pdu_diag,
)
from pymodbus.pdu.device import CommunicationRestartEvent, EnteredListenModeEvent
from pymodbus.pdu.pdu_other import PDUgetCommEventCounter, PDUgetCommEventLog
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


PORT = 5110
READ_ONE_REGISTER = b"\x03\x00\x00\x00\x01"
FORCE_LISTEN_ONLY = b"\x08\x00\x04\x00\x00"
UNKNOWN_FUNCTION = b"\x64"


def _devices() -> list[SimDevice]:
    """Return one device with 10 holding registers."""
    return [
        SimDevice(
            1, simdata=[SimData(0, count=10, values=0, datatype=DataType.REGISTERS)]
        )
    ]


def _frame(device_id: int, pdu: bytes, transaction_id: int = 1) -> bytes:
    """MBAP header for one request with the given PDU."""
    return (
        transaction_id.to_bytes(2, "big")
        + b"\x00\x00"
        + (len(pdu) + 1).to_bytes(2, "big")
        + bytes([device_id])
        + pdu
    )


async def test_counters_and_comm_event_log():
    """FC8 counters, FC11 and FC12 follow the requests the server handled."""
    server = ModbusTcpServer(context=_devices(), address=("127.0.0.1", PORT))
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    client = AsyncModbusTcpClient("127.0.0.1", port=PORT)
    await client.connect()
    try:
        for _ in range(5):
            assert not (await client.read_holding_registers(0, device_id=1)).isError()
        assert (await client.read_holding_registers(50, device_id=1)).isError()

        rr = await client.diag_read_bus_message_count(device_id=1)
        assert isinstance(rr, PDUreturnBusMessageCount)
        assert rr.message == (7).to_bytes(2, "big")
        rr = await client.diag_read_bus_exception_error_count(device_id=1)
        assert isinstance(rr, PDUreturnBusExceptionErrorCount)
        assert rr.message == (1).to_bytes(2, "big")
        rr = await client.diag_read_device_message_count(device_id=1)
        assert isinstance(rr, PDUreturnDeviceMessageCount)
        assert rr.message == (9).to_bytes(2, "big")

        for _ in range(2):
            rr = await client.diag_get_comm_event_counter(device_id=1)
            assert isinstance(rr, PDUgetCommEventCounter)
            assert rr.count == 9

        rr = await client.diag_get_comm_event_log(device_id=1)
        assert isinstance(rr, PDUgetCommEventLog)
        assert rr.message_count == 12
        assert rr.event_count == 10
        assert rr.events == [0x40] * 10

        await client.diag_clear_counters(device_id=1)
        mcb = server.context.getMCB(1)
        assert all(value == 0 for _, value in mcb.counters)
        assert mcb.counters.Event == 0
        assert mcb.events == []
    finally:
        client.close()
        await server.shutdown()
        task.cancel()


async def test_busy_nak_and_listen_only(monkeypatch):
    """Busy and NAK exceptions, listen only and restart are counted."""
    server = ModbusTcpServer(context=_devices(), address=("127.0.0.1", PORT + 1))
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    client = AsyncModbusTcpClient("127.0.0.1", port=PORT + 1, retries=0, timeout=0.3)
    await client.connect()
    try:
        for code in (ExcCodes.DEVICE_BUSY, ExcCodes.NEGATIVE_ACKNOWLEDGE):

            async def answer(self, _get, _set, code=code):
                return PDUexception(self.dev_id, self.function_code, code)

            monkeypatch.setattr(PDUreadHoldingRegisters, "build_response", answer)
            assert (await client.read_holding_registers(0, device_id=1)).isError()
        monkeypatch.undo()
        mcb = server.context.getMCB(1)
        assert mcb.counters.DEVICE_BUSY == 1
        assert mcb.counters.DeviceNAK == 1
        assert mcb.counters.BusExceptionError == 2
        assert mcb.counters.Event == 2
        assert len(mcb.events) == 2

        await client.diag_force_listen_only(device_id=1)
        await asyncio.sleep(0.1)
        mcb = server.context.getMCB(1)
        assert mcb.counters.DeviceNoResponse == 1
        assert mcb.counters.Event == 4
        assert isinstance(mcb.events[0], EnteredListenModeEvent)

        with pytest.raises(ModbusIOException):
            await client.read_holding_registers(0, device_id=1)
        mcb = server.context.getMCB(1)
        assert mcb.counters.DeviceNoResponse == 2
        assert mcb.counters.Event == 4

        # the device was in listen only mode, so the restart is not answered
        with pytest.raises(ModbusIOException):
            await client.diag_restart_communication(False, device_id=1)
        mcb = server.context.getMCB(1)
        assert {name: count for name, count in mcb.counters if count} == {
            "DeviceNoResponse": 1
        }
        assert mcb.counters.Event == 1
        assert len(mcb.events) == 5
        assert isinstance(mcb.events[0], CommunicationRestartEvent)

        assert not (
            await client.diag_restart_communication(True, device_id=1)
        ).isError()
        mcb = server.context.getMCB(1)
        assert mcb.counters.Event == 1
        assert isinstance(mcb.events[0], CommunicationRestartEvent)

        assert not (
            await client.diag_restart_communication(False, device_id=1)
        ).isError()
        mcb = server.context.getMCB(1)
        assert mcb.counters.Event == 1
        assert len(mcb.events) == 2
        assert isinstance(mcb.events[0], CommunicationRestartEvent)
    finally:
        client.close()
        await server.shutdown()
        task.cancel()


@pytest.mark.parametrize(("toggle", "events"), [(False, 3), (True, 1)])
async def test_restart_clears_counters(toggle, events):
    """A restart clears the counters, with and without clearing the event log."""
    server = ModbusTcpServer(context=_devices(), address=("127.0.0.1", PORT + 5))
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    client = AsyncModbusTcpClient("127.0.0.1", port=PORT + 5)
    await client.connect()
    try:
        await client.read_holding_registers(0, device_id=1)
        await client.read_holding_registers(500, device_id=1)
        mcb = server.context.getMCB(1)
        assert mcb.counters.BusMessage == 2
        assert mcb.counters.BusExceptionError == 1

        await client.diag_restart_communication(toggle, device_id=1)
        assert not any(count for _, count in mcb.counters)
        assert mcb.counters.Event == 1
        assert len(mcb.events) == events
    finally:
        client.close()
        await server.shutdown()
        task.cancel()


async def test_broadcast_and_undecoded_requests():
    """A broadcast is counted without event, an undecoded request as exception."""
    server = ModbusTcpServer(
        context=_devices(), address=("127.0.0.1", PORT + 2), broadcast_enable=True
    )
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    reader, writer = await asyncio.open_connection("127.0.0.1", PORT + 2)
    try:
        writer.write(_frame(0, READ_ONE_REGISTER))
        await writer.drain()
        await asyncio.sleep(0.2)
        mcb = server.context.getMCB(1)
        assert mcb.counters.BusMessage == 1
        assert mcb.counters.DeviceMessage == 1
        assert mcb.counters.Event == 1

        writer.write(_frame(1, UNKNOWN_FUNCTION, 2))
        await writer.drain()
        assert (await asyncio.wait_for(reader.read(64), timeout=0.5))[-2:] == (
            b"\xe4\x01"
        )
        mcb = server.context.getMCB(1)
        assert mcb.counters.BusMessage == 2
        assert mcb.counters.DeviceMessage == 2
        assert mcb.counters.BusExceptionError == 1
        assert mcb.counters.Event == 2

        writer.write(_frame(7, UNKNOWN_FUNCTION, 3))
        await writer.drain()
        await asyncio.wait_for(reader.read(64), timeout=0.5)
        mcb = server.context.getMCB(1)
        assert mcb.counters.BusMessage == 2

        writer.write(_frame(1, FORCE_LISTEN_ONLY, 4))
        await writer.drain()
        await asyncio.sleep(0.1)
        writer.write(_frame(1, UNKNOWN_FUNCTION, 5))
        await writer.drain()
        await asyncio.sleep(0.2)
        mcb = server.context.getMCB(1)
        assert mcb.counters.DeviceNoResponse == 3
        assert mcb.counters.BusExceptionError == 1
        assert mcb.counters.Event == 4
    finally:
        writer.close()
        await server.shutdown()
        task.cancel()


@pytest.mark.parametrize(
    ("pdu_class", "counter"),
    [
        (pdu_diag.PDUreturnBusMessageCount, "BusMessage"),
        (pdu_diag.PDUreturnBusCommunicationErrorCount, "BusCommunicationError"),
        (pdu_diag.PDUreturnBusExceptionErrorCount, "BusExceptionError"),
        (pdu_diag.PDUreturnDeviceMessageCount, "DeviceMessage"),
        (pdu_diag.PDUreturnDeviceNoResponseCount, "DeviceNoResponse"),
        (pdu_diag.PDUreturnDeviceNAKCount, "DeviceNAK"),
        (pdu_diag.PDUreturnDeviceBusyCount, "DEVICE_BUSY"),
        (pdu_diag.PDUreturnDeviceBusCharacterOverrunCount, "BusCharacterOverrun"),
        (pdu_diag.PDUreturnIopOverrunCount, "BusCharacterOverrun"),
    ],
)
async def test_counter_restarts_from_0(pdu_class, counter):
    """A counter restarts from 0 after 65535 and is still answered."""
    request = pdu_class(True, 1)
    request.control = ModbusControlBlock()
    setattr(request.control.counters, counter, 0xFFFF)
    response = await request.build_response(None, None)
    assert response.message == b"\xff\xff"
    request.control.counters.update({counter: 1})
    assert not getattr(request.control.counters, counter)
    response = await request.build_response(None, None)
    assert response.message == b"\x00\x00"


async def test_comm_event_counters_restart_from_0():
    """FC11 and FC12 are still answered after 65535 events and messages."""
    control = ModbusControlBlock()
    control.counters.Event = 0x10001
    control.counters.BusMessage = 0x10002
    event_counter = PDUgetCommEventCounter(True, 1)
    event_counter.control = control
    response = await event_counter.build_response(None, None)  # type: ignore[arg-type]
    assert response.to_bytes() == b"\x01\x0b\x00\x00\x00\x01"
    event_log = PDUgetCommEventLog(True, 1)
    event_log.control = control
    response = await event_log.build_response(None, None)  # type: ignore[arg-type]
    assert response.to_bytes() == b"\x01\x0c\x06\x00\x00\x00\x01\x00\x02"
