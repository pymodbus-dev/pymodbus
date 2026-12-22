"""FC8/04 Force Listen Only Mode must silence the device (#3197).

The Modbus Application Protocol spec, 6.8, sub-function 04: a device that
receives Force Listen Only Mode answers nothing, neither to that request nor to
the requests that follow, until it is restarted. The server currently answers
the FC8/04 request and keeps serving everything after it.
"""

import asyncio

import pytest

from pymodbus.client import AsyncModbusTcpClient
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.exceptions import ModbusIOException
from pymodbus.server import StartAsyncTcpServer


PORT = 5099


@pytest.mark.asyncio
async def test_force_listen_only_silences_the_device():
    """A read after FC8/04 gets no answer, the client times out instead."""
    store = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * 10))
    context = ModbusServerContext(devices={1: store}, single=False)
    server = asyncio.create_task(
        StartAsyncTcpServer(context=context, address=("127.0.0.1", PORT))
    )
    await asyncio.sleep(1.0)

    client = AsyncModbusTcpClient("127.0.0.1", port=PORT, timeout=0.3, retries=0)
    await client.connect()
    try:
        before = await client.read_holding_registers(0, count=1, device_id=1)
        assert not before.isError()

        await client.diag_force_listen_only(device_id=1)
        await asyncio.sleep(0.3)

        with pytest.raises(ModbusIOException):
            await client.read_holding_registers(0, count=1, device_id=1)
    finally:
        client.close()
        server.cancel()


@pytest.mark.asyncio
async def test_restart_communications_option_ends_listen_only():
    """FC8/01 is the only request a silent device still processes (6.8)."""
    store = ModbusDeviceContext(hr=ModbusSequentialDataBlock(1, [0] * 10))
    context = ModbusServerContext(devices={1: store}, single=False)
    server = asyncio.create_task(
        StartAsyncTcpServer(context=context, address=("127.0.0.1", PORT + 1))
    )
    await asyncio.sleep(1.0)

    client = AsyncModbusTcpClient("127.0.0.1", port=PORT + 1, timeout=0.3, retries=0)
    await client.connect()
    try:
        await client.diag_force_listen_only(device_id=1)
        await asyncio.sleep(0.3)

        # The device is silent, so FC8/01 gets no answer, but it is the one
        # request that still runs and brings the port back.
        await client.diag_restart_communication(
            True, device_id=1, no_response_expected=True
        )
        await asyncio.sleep(0.3)

        after = await client.read_holding_registers(0, count=1, device_id=1)
        assert not after.isError(), "FC8/01 must end listen only mode"
    finally:
        client.close()
        server.cancel()
