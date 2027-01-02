"""FC8/03 Change ASCII Input Delimiter, client and server on a real connection.

The server ends its messages with the new character as soon as it has handled
the request, so the client must do the same or it never sees a response again.
"""

import asyncio

from pymodbus import FramerType
from pymodbus.client import AsyncModbusTcpClient, ModbusTcpClient
from pymodbus.pdu import PDUchangeAsciiInputDelimiter
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


PORT = 5130


def _device() -> SimDevice:
    """Return a device with 10 holding registers."""
    return SimDevice(
        1, simdata=[SimData(0, count=10, values=7, datatype=DataType.REGISTERS)]
    )


async def test_async_client_follows_ascii_delimiter():
    """The client keeps talking to a device after changing its delimiter."""
    wire: list[tuple[bool, bytes]] = []

    def trace_packet(sending: bool, data: bytes) -> bytes:
        wire.append((sending, data))
        return data

    server = ModbusTcpServer(
        context=_device(), framer=FramerType.ASCII, address=("127.0.0.1", PORT)
    )
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    client = AsyncModbusTcpClient(
        "127.0.0.1",
        port=PORT,
        framer=FramerType.ASCII,
        timeout=0.5,
        retries=0,
        trace_packet=trace_packet,
    )
    await client.connect()
    try:
        rr = await client.read_holding_registers(0, count=2, device_id=1)
        assert rr.registers == [7, 7]
        rr = await client.diag_change_ascii_input_delimeter(delimiter=0x3D, device_id=1)
        assert isinstance(rr, PDUchangeAsciiInputDelimiter)
        assert server.context.getMCB(1).delimiter == b"="
        for _ in range(2):
            rr = await client.read_holding_registers(0, count=2, device_id=1)
            assert rr.registers == [7, 7]
        assert wire == [
            (True, b":010300000002FA\r\n"),
            (False, b":01030400070007EA\r\n"),
            (True, b":010800033D00B7\r\n"),
            (False, b":010800033D00B7\r="),
            (True, b":010300000002FA\r="),
            (False, b":01030400070007EA\r="),
            (True, b":010300000002FA\r="),
            (False, b":01030400070007EA\r="),
        ]
    finally:
        client.close()
        await server.shutdown()
        task.cancel()


def _sync_requests() -> list[list[int]]:
    """Change the delimiter and read with the sync client."""
    with ModbusTcpClient(
        "127.0.0.1", port=PORT + 1, framer=FramerType.ASCII, timeout=0.5, retries=0
    ) as client:
        client.diag_change_ascii_input_delimeter(delimiter=0x3D, device_id=1)
        return [
            list(client.read_holding_registers(0, count=2, device_id=1).registers)
            for _ in range(2)
        ]


async def test_sync_client_follows_ascii_delimiter():
    """The sync client keeps talking to a device after changing its delimiter."""
    server = ModbusTcpServer(
        context=_device(), framer=FramerType.ASCII, address=("127.0.0.1", PORT + 1)
    )
    task = asyncio.create_task(server.serve_forever())
    await asyncio.sleep(0.5)
    try:
        assert await asyncio.to_thread(_sync_requests) == [[7, 7]] * 2
    finally:
        await server.shutdown()
        task.cancel()
