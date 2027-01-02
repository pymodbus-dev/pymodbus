"""Test clients with a device that answers one request after the timeout."""

import asyncio

import pytest

from pymodbus import AsyncModbusTcpClient, FramerType, ModbusTcpClient
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


TIMEOUT = 0.3


@pytest.mark.parametrize("framer", [FramerType.RTU, FramerType.ASCII])
@pytest.mark.parametrize("use_sync", [False, True])
class TestLateResponse:
    """A late response is not used as response to the following requests."""

    @pytest.fixture(name="use_port")
    async def start_device(self, framer, base_ports):
        """Start a server, that is slow only for the first request."""
        base_ports[self.__class__.__name__] += 1
        port = base_ports[self.__class__.__name__]
        delays = [TIMEOUT + 0.1]
        # a serial device handles one request at a time, each takes some time.
        lock = asyncio.Lock()

        async def action(*_args):
            async with lock:
                await asyncio.sleep(delays.pop() if delays else 0.05)

        device = SimDevice(
            1,
            # the value of each register is its address.
            simdata=SimData(0, values=list(range(500)), datatype=DataType.REGISTERS),
            action=action,
        )
        server = ModbusTcpServer(device, framer=framer, address=("127.0.0.1", port))
        await server.serve_forever(background=True)
        yield port
        await server.shutdown()

    @staticmethod
    async def call(use_sync, port, framer, requests):
        """Call the client methods, and return the responses."""
        if use_sync:
            sync_client = ModbusTcpClient(
                "127.0.0.1", port=port, framer=framer, timeout=TIMEOUT
            )

            def run():
                assert sync_client.connect()
                result = [
                    getattr(sync_client, name)(*params, **kwargs)
                    for name, params, kwargs in requests
                ]
                sync_client.close()
                return result

            return await asyncio.to_thread(run)
        client = AsyncModbusTcpClient(
            "127.0.0.1", port=port, framer=framer, timeout=TIMEOUT
        )
        assert await client.connect()
        result = [
            await getattr(client, name)(*params, **kwargs)
            for name, params, kwargs in requests
        ]
        client.close()
        return result

    async def test_read(self, use_sync, framer, use_port):
        """Each read returns the registers it asked for."""
        reads = [(100, 2), (200, 3), (300, 4), (400, 5)]
        responses = await self.call(
            use_sync,
            use_port,
            framer,
            [
                ("read_holding_registers", (address,), {"count": count})
                for address, count in reads
            ],
        )
        assert [response.registers for response in responses] == [
            list(range(address, address + count)) for address, count in reads
        ]

    async def test_write(self, use_sync, framer, use_port):
        """Each write is confirmed by its own response."""
        responses = await self.call(
            use_sync,
            use_port,
            framer,
            [("write_register", (address, 5), {}) for address in (7, 8, 9)],
        )
        assert [response.address for response in responses] == [7, 8, 9]
