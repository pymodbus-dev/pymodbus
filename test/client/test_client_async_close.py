"""Test close() of an async client that waits for the response to a request."""

import asyncio

import pytest

from examples.client_async import setup_async_client


@pytest.mark.parametrize("use_host", ["localhost"])
@pytest.mark.parametrize(
    ("use_comm", "use_framer"),
    [
        ("tcp", "socket"),
        ("tls", "socket"),
        ("udp", "socket"),
        ("serial", "rtu"),
    ],
)
class TestAsyncClientClose:
    """Test close() of an async client with a running server."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[index, name-defined]
        return base_ports[__class__.__name__]  # type: ignore[index, name-defined]

    async def test_close_during_request(self, mock_server, mock_clc):
        """Test a request ends after one timeout, without its 3 retries."""
        assert mock_server
        client = setup_async_client(cmdline=mock_clc)
        assert await client.connect()
        client.ctx.comm_params.timeout_connect = 0.5
        request = asyncio.ensure_future(client.read_holding_registers(1, device_id=1))
        await asyncio.sleep(0)  # sends the request, the response comes later.
        client.close()
        done, _ = await asyncio.wait([request], timeout=1.25)
        assert done, "the request continues with its retries"
        assert request.exception()
