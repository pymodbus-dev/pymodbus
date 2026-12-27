"""Test transport."""

import asyncio
from unittest import mock

import pytest

from pymodbus.transport.transport import NULLMODEM_HOST, CommType


class TestTransportReconnect:
    """Test transport module, base part."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[name-defined,index]
        return base_ports[__class__.__name__]  # type: ignore[name-defined,index]

    async def test_no_reconnect_call(self, client):
        """Test connection_lost()."""
        client.loop = asyncio.get_running_loop()
        client.call_create = mock.AsyncMock(return_value=(None, None))
        await client.connect()
        client.connection_lost(RuntimeError("Connection lost"))
        assert not client.reconnect_task
        assert not client.reconnect_delay_current
        assert client.call_create.called
        client.close()

    async def test_reconnect_call(self, client):
        """Test connection_lost()."""
        client.loop = asyncio.get_running_loop()
        client.call_create = mock.AsyncMock(return_value=(None, None))
        await client.connect()
        client.connection_made(mock.Mock())
        client.connection_lost(RuntimeError("Connection lost"))
        assert client.reconnect_task
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.reconnect_task
        assert client.call_create.call_count == 2
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay * 2
        client.close()

    async def test_multi_reconnect_call(self, client):
        """Test connection_lost()."""
        client.loop = asyncio.get_running_loop()
        client.call_create = mock.AsyncMock(return_value=(None, None))
        await client.connect()
        client.connection_made(mock.Mock())
        client.connection_lost(RuntimeError("Connection lost"))
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.call_create.call_count == 2
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay * 2
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.call_create.call_count >= 3
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay_max
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.call_create.call_count >= 4
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay_max
        client.close()

    async def test_reconnect_call_ok(self, client):
        """Test connection_lost()."""
        client.loop = asyncio.get_running_loop()
        client.call_create = mock.AsyncMock(return_value=(mock.Mock(), mock.Mock()))
        await client.connect()
        client.connection_made(mock.Mock())
        client.connection_lost(RuntimeError("Connection lost"))
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.call_create.call_count == 2
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay
        assert not client.reconnect_task
        client.close()

    @pytest.mark.parametrize("close", [False, True])
    async def test_connect_while_reconnecting(self, client, close):
        """Test connect() while the reconnect is connecting, makes one connection.

        Also when the app calls close() just before connect().
        """
        transport = mock.Mock()
        transport.is_closing.return_value = False
        made = []

        async def slow_connection():
            """Simulate a connection that takes time."""
            await asyncio.sleep(0.2)
            made.append(transport)
            client.connection_made(transport)
            return transport, client

        client.call_create = slow_connection
        client.connection_made(mock.Mock())
        client.connection_lost(RuntimeError("Connection lost"))
        await asyncio.sleep(client.comm_params.reconnect_delay + 0.1)
        assert client.connect_lock.locked()
        if close:
            client.close()
        assert await client.connect()
        await asyncio.sleep(0.5)
        assert len(made) == 1
        assert client.transport == transport
        assert not client.is_closing
        client.close()

    async def test_connect_twice_close_between(self, client):
        """Test connect(), close() and connect(), while the first is connecting."""
        transport = mock.Mock()
        transport.is_closing.return_value = False

        async def slow_connection():
            """Simulate a connection that takes time."""
            await asyncio.sleep(0.2)
            client.connection_made(transport)
            return transport, client

        client.call_create = slow_connection
        first = asyncio.create_task(client.connect())
        await asyncio.sleep(0.1)
        client.close()
        assert await client.connect()
        assert await first
        assert client.transport == transport
        assert not client.is_closing
        client.close()

    @pytest.mark.parametrize(("closing", "attempts"), [(False, 2), (True, 3)])
    async def test_connect_while_waiting_to_reconnect(self, client, closing, attempts):
        """Test the reconnect keeps a connection made in the meantime, if it is open."""
        transport = mock.Mock()
        transport.is_closing.return_value = closing
        client.call_create = mock.AsyncMock(return_value=(transport, mock.Mock()))
        await client.connect()
        client.connection_made(mock.Mock())
        client.connection_lost(RuntimeError("Connection lost"))
        await client.connect()
        await asyncio.sleep(client.reconnect_delay_current * 1.8)
        assert client.call_create.call_count == attempts
        assert not client.reconnect_task
        client.close()

    @pytest.mark.parametrize(
        ("use_comm_type", "use_host"),
        [
            (CommType.TCP, "localhost"),
            (CommType.TLS, "localhost"),
            (CommType.UDP, "localhost"),
            (CommType.SERIAL, NULLMODEM_HOST),
        ],
    )
    async def test_listen_disconnect(self, server):
        """Test listen()."""
        assert await server.listen()
        assert server.transport
        server.connection_lost(None)
        assert not server.transport
        await asyncio.sleep(1.5)
        assert server.transport
        server.close()
        assert not server.transport

    async def test_relisten_call(self, server):
        """Test connection_lost()."""
        server.loop = asyncio.get_running_loop()
        await server.listen()
        server.connection_lost(RuntimeError("Listener disconnected lost"))
        assert server.reconnect_task
        server.close()
