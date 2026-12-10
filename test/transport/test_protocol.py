"""Test transport."""

import asyncio
from unittest import mock

import pytest

from pymodbus.transport import (
    CommType,
)
from pymodbus.transport.transport import RefusedConnection


COMM_TYPES = [
    CommType.TCP,
    CommType.TLS,
    CommType.UDP,
    CommType.SERIAL,
]


class TestTransportProtocol1:
    """Test transport module."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[name-defined,index]
        return base_ports[__class__.__name__]  # type: ignore[name-defined,index]

    @pytest.mark.parametrize("use_comm_type", COMM_TYPES)
    async def test_init_client(self, client):
        """Test init client."""
        assert not client.is_server

    @pytest.mark.parametrize("use_comm_type", COMM_TYPES)
    async def test_init_server(self, server):
        """Test init server."""
        assert not server.active_connections
        assert server.is_server

    @pytest.mark.parametrize("use_comm_type", COMM_TYPES)
    async def test_init_client_id(self, client):
        """Test init client id."""
        assert client.unique_id == str(id(client))

    async def test_init_source_addr(self, use_clc, dummy_protocol):
        """Test callbacks."""
        use_clc.source_address = ("localhost", 112)
        dummy_protocol(use_clc, True)

    def test_init_sync(self, use_clc, dummy_protocol):
        """Test callbacks."""
        use_clc.source_address = ("localhost", 112)
        dummy_protocol(use_clc, True, is_sync=True)

    async def test_init_source_addr_none(self, use_clc, dummy_protocol):
        """Test callbacks."""
        use_clc.source_address = None
        dummy_protocol(use_clc, True)

    async def test_loop_connect(self, client, dummy_protocol):
        """Test properties."""
        client.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        assert await client.connect()

    async def test_loop_listen(self, server, dummy_protocol):
        """Test properties."""
        server.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        server.loop = asyncio.get_running_loop()
        assert await server.listen()
        assert server.loop

    async def test_connect_ok(self, client, dummy_protocol):
        """Test properties."""
        client.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        assert await client.connect()

    async def test_connect_not_ok(self, client, dummy_protocol):
        """Test properties."""
        client.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        client.call_create.side_effect = asyncio.TimeoutError("test")
        assert not await client.connect()

    async def test_listen_ok(self, server, dummy_protocol):
        """Test listen_tcp()."""
        server.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        assert await server.listen()

    async def test_listen_not_ok(self, server, dummy_protocol):
        """Test listen_tcp()."""
        server.call_create = mock.AsyncMock(return_value=(dummy_protocol(), None))
        server.call_create.side_effect = OSError("testing")
        assert not await server.listen()

    async def test_connection_made(self, client, use_clc, dummy_protocol):
        """Test connection_made()."""
        client.connection_made(dummy_protocol())
        assert client.transport
        assert not client.recv_buffer
        assert not client.reconnect_task
        assert client.reconnect_delay_current == use_clc.reconnect_delay
        client.callback_connected.assert_called_once()

    async def test_connection_lost(self, client, dummy_protocol):
        """Test connection_lost()."""
        client.connection_lost(RuntimeError("not implemented"))
        client.connection_made(dummy_protocol())
        client.connection_lost(RuntimeError("not implemented"))
        assert not client.transport
        assert not client.recv_buffer
        assert client.reconnect_task
        client.callback_disconnected.assert_called_once()
        client.close()
        assert not client.reconnect_task
        assert not client.reconnect_delay_current

    async def test_data_received_rest(self, client):
        """Test data_received."""
        client.callback_data = mock.MagicMock(return_value=2)
        client.data_received(b"123456")
        client.callback_data.assert_called_once()
        assert client.recv_buffer == b"3456"
        client.data_received(b"789")
        assert client.recv_buffer == b"56789"

    async def test_data_received_all(self, client):
        """Test data_received."""
        test_data = b"123"
        client.callback_data = mock.MagicMock(return_value=len(test_data))
        client.data_received(test_data)
        assert not client.recv_buffer

    async def test_datagram(self, client):
        """Test datagram_received()."""
        client.callback_data = mock.MagicMock()
        client.datagram_received(b"abc", "127.0.0.1")
        client.callback_data.assert_called_once()

    async def test_data_received_frames_above_buffer_size(self, client):
        """Test data_received(), frames that arrive together are decoded, not dropped."""
        client.max_buffer_size = 10
        client.callback_data = mock.MagicMock(
            side_effect=lambda data, addr=None: len(data)
        )
        client.data_received(b"x" * 25)
        client.callback_data.assert_called_once_with(b"x" * 25, addr=None)
        assert not client.recv_buffer

    async def test_datagram_buffer_overrun(self, client):
        """Test datagram_received()."""
        client.callback_data = mock.MagicMock(return_value=0)
        client.recv_buffer = bytearray([0x01] * 2000)
        client.datagram_received(b"abc", "127.0.0.1")
        assert client.recv_buffer == b""

    @pytest.mark.parametrize("use_comm_type", [CommType.UDP])
    async def test_datagram_rest_not_joined(self, client):
        """Test datagram_received(), the rest of a datagram is not joined with the next one."""
        client.callback_data = mock.MagicMock(return_value=0)
        client.datagram_received(b"\x00\x01\x00\x00", ("127.0.0.1", 5020))
        client.datagram_received(b"\x00\x02\x00\x00", ("127.0.0.2", 5020))
        client.callback_data.assert_called_with(
            b"\x00\x02\x00\x00", addr=("127.0.0.2", 5020)
        )

    async def test_callback_connected(self, use_clc, dummy_protocol):
        """Test callbacks."""
        client = dummy_protocol(use_clc, False)
        client.callback_connected()

    async def test_callback_disconnected(self, use_clc, dummy_protocol):
        """Test callbacks."""
        client = dummy_protocol(use_clc, False)
        client.callback_disconnected(Exception("test"))

    async def test_callback_data(self, use_clc, dummy_protocol):
        """Test callbacks."""
        client = dummy_protocol(use_clc, False)
        client.callback_data(b"abcd")

    async def test_handle_local_echo(self, client):
        """Test send()."""
        client.comm_params.handle_local_echo = True
        client.transport = mock.Mock()
        test_data = b"abc"
        client.send(test_data)
        client.data_received(test_data)
        assert not client.recv_buffer
        client.data_received(test_data)
        assert client.recv_buffer == test_data
        assert not client.sent_buffer

    async def test_handle_local_echo_udp(self, client):
        """Test send()."""
        client.comm_params.handle_local_echo = True
        client.transport = mock.Mock()
        test_data = b"abc"
        client.send(test_data)
        client.datagram_received(test_data, ("127.0.0.1", 502))
        assert not client.recv_buffer
        assert not client.sent_buffer
        client.datagram_received(test_data, ("127.0.0.1", 502))
        assert client.recv_buffer == test_data
        assert not client.sent_buffer

    async def test_handle_local_echo_none(self, client):
        """Test send()."""
        client.comm_params.handle_local_echo = True
        client.transport = mock.Mock()
        test_data = b"abc"
        client.send(b"no echo")
        client.datagram_received(test_data, ("127.0.0.1", 502))
        assert client.recv_buffer == test_data
        assert not client.sent_buffer

    async def test_handle_local_echo_partial(self, client):
        """Test send()."""
        client.comm_params.handle_local_echo = True
        client.transport = mock.Mock()
        client.send(b"partial")
        client.datagram_received(b"par", ("127.0.0.1", 502))
        client.datagram_received(b"tialresponse", ("127.0.0.1", 502))
        assert client.recv_buffer == b"response"
        assert not client.sent_buffer

    async def test_handle_no_transport(self, client):
        """Test send()."""
        client.transport = None
        client.send(b"partial")
        assert not client.sent_buffer


class TestTransportProtocol2:
    """Test transport module."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[name-defined,index]
        return base_ports[__class__.__name__]  # type: ignore[name-defined,index]

    async def test_eof_received(self, client):
        """Test eof_received."""
        client.eof_received()

    async def test_error_received(self, client):
        """Test error_received."""
        client.error_received(Exception("test call"))

    async def test_send(self, client):
        """Test send()."""
        client.transport = mock.Mock()
        client.send(b"abc")

    async def test_send_udp(self, client):
        """Test send()."""
        client.transport = mock.Mock()
        client.comm_params.comm_type = CommType.UDP
        client.send(b"abc", addr=("localhost", 502))

    async def test_send_udp_no_addr(self, client):
        """Test send()."""
        client.transport = mock.Mock()
        client.comm_params.comm_type = CommType.UDP
        client.send(b"abc")

    async def test_close_connection(self, server, dummy_protocol):
        """Test close()."""
        prot = dummy_protocol()
        prot.close = mock.MagicMock()
        server.connection_made(prot)
        server.recv_buffer = b"abc"
        server.reconnect_task = mock.MagicMock()
        server.close()
        prot.close.assert_called_once()
        assert not server.recv_buffer

    async def test_close_listen(self, server, dummy_protocol):
        """Test close()."""
        prot = dummy_protocol()
        prot.close = mock.MagicMock()
        await server.listen()
        server.active_connections = {"a": prot}
        server.close()
        server.close()
        assert not server.active_connections

    async def test_close2(self, server, client, dummy_protocol):
        """Test close()."""
        prot = dummy_protocol()
        prot.abort = mock.Mock()
        prot.close = mock.Mock()
        client.connection_made(prot)
        client.recv_buffer = b"abc"
        client.reconnect_task = mock.MagicMock()
        client.listener = server
        server.active_connections = {client.unique_id: dummy_protocol}
        client.close()
        assert not server.active_connections

    async def test_reset_delay(self, client, use_clc):
        """Test reset_delay()."""
        client.reconnect_delay_current += 5.17
        client.reset_delay()
        assert client.reconnect_delay_current == use_clc.reconnect_delay

    async def test_is_active(self, client):
        """Test is_active()."""
        assert not client.is_active()
        client.connection_made(mock.Mock())
        assert client.is_active()
        client.close()

    async def test_create_nullmodem(self, client, server):
        """Test create_nullmodem."""
        assert not await client.connect()
        await server.listen()
        assert await client.connect()
        client.close()
        server.close()

    async def test_connection_registered(self, server, dummy_protocol):
        """Test a connection is registered when it is established."""
        protocol = server.handle_new_connection()
        assert not server.active_connections
        protocol.connection_made(dummy_protocol())
        assert server.active_connections == {protocol.unique_id: protocol}

    async def test_connection_closed_before_established(self, server):
        """Test a connection can be closed before it is registered."""
        server.handle_new_connection().close()
        assert not server.active_connections

    async def test_handle_new_connection_full(self, server, dummy_protocol):
        """Test a full listener refuses the connection, and closes it."""
        server.comm_params.max_connections = 1
        server.handle_new_connection().connection_made(dummy_protocol())
        assert server.is_full()
        refused = server.handle_new_connection()
        assert isinstance(refused, RefusedConnection)
        transport = mock.Mock()
        refused.connection_made(transport)
        transport.abort.assert_called_once()
        assert len(server.active_connections) == 1

    @pytest.mark.parametrize("closing", [False, True])
    async def test_connection_refused_late(self, server, closing, dummy_protocol):
        """Test a connection that is too late is aborted and never delivers data."""
        server.comm_params.max_connections = 1
        protocol = server.handle_new_connection()
        protocol.callback_connected = mock.Mock()
        protocol.callback_data = mock.Mock(return_value=0)
        protocol.callback_disconnected = mock.Mock()
        if closing:
            server.is_closing = True
        else:
            server.handle_new_connection().connection_made(dummy_protocol())
        active = dict(server.active_connections)
        transport = mock.Mock()
        protocol.connection_made(transport)
        transport.abort.assert_called_once()
        protocol.data_received(b"abc")
        protocol.connection_lost(None)
        assert server.active_connections == active
        protocol.callback_connected.assert_not_called()
        protocol.callback_data.assert_not_called()
        protocol.callback_disconnected.assert_not_called()

    async def test_handle_new_connection(self, client, server):
        """Test handle_new_connection()."""
        server.handle_new_connection()
        client.handle_new_connection()

    async def test_do_reconnect(self, client):
        """Test do_reconnect()."""
        client.comm_params.reconnect_delay = 0.01
        client.connect = mock.AsyncMock(side_effect=[False, True])
        await client.do_reconnect()
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay * 2
        assert not client.reconnect_task
        client.connect.side_effect = asyncio.CancelledError("stop loop")
        await client.do_reconnect()
        assert client.reconnect_delay_current == client.comm_params.reconnect_delay
        assert not client.reconnect_task

    async def test_with_magic(self, client):
        """Test magic."""
        client.close = mock.MagicMock()
        async with client:
            pass
        client.close.assert_called_once()

    async def test_str_magic(self, use_clc, client):
        """Test magic."""
        assert str(client) == f"DummyProtocol({use_clc.comm_name})"

    @pytest.mark.parametrize("use_host", ["socket://localhost:5005", "/dev/tty"])
    @pytest.mark.parametrize("use_comm_type", [CommType.SERIAL])
    async def test_init_serial(self, use_cls, dummy_protocol):
        """Test server serial with socket."""
        dummy_protocol(use_cls, True)

    @pytest.mark.parametrize("use_host", ["socket://localhost:5006"])
    @pytest.mark.parametrize("use_comm_type", [CommType.SERIAL])
    async def test_init_create_serial(self, use_cls, dummy_protocol):
        """Test server serial with socket."""
        protocol = dummy_protocol(use_cls, True)
        await protocol.listen()

    @pytest.mark.parametrize("use_host", ["localhost"])
    @pytest.mark.parametrize("use_comm_type", [CommType.UDP])
    @pytest.mark.parametrize("is_server", [True, False])
    async def test_init_udp(self, is_server, use_cls, use_clc, dummy_protocol):
        """Test server/client udp."""
        if is_server:
            dummy_protocol(use_cls, True)
        else:
            dummy_protocol(use_clc, False)
