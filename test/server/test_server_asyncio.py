"""Test server asyncio."""

import asyncio
import logging
import os
import select
import ssl
from asyncio import CancelledError, Task
from contextlib import suppress
from typing import Any, cast
from unittest import mock

import pytest

from examples.helper import generate_ssl, get_certificate
from pymodbus import FramerType
from pymodbus.exceptions import NoSuchIdException, ParameterException
from pymodbus.server import (
    ModbusBaseServer,
    ModbusSerialServer,
    ModbusTcpServer,
    ModbusTlsServer,
    ModbusUdpServer,
)
from pymodbus.server.requesthandler import ServerRequestHandler
from pymodbus.simulator import DataType, SimData, SimDevice
from pymodbus.simulator.simcore import SimCore


_logger = logging.getLogger()

SERV_IP = "127.0.0.1"
SERV_ADDR = ("127.0.0.1", 0)
TEST_DATA = b"\x01\x00\x00\x00\x00\x06\x01\x03\x00\x00\x00\x01"


class BasicClient(asyncio.BaseProtocol):
    """Basic client."""

    connected: asyncio.Future
    data: bytes
    received_data: bytes
    done: asyncio.Future
    eof: asyncio.Future
    transport: asyncio.BaseTransport | None = None
    protocol: asyncio.BaseProtocol | None = None

    def connection_made(self, transport):
        """Get Connection made."""
        _logger.debug("TEST Client connected")
        BasicClient.connected.set_result(True)

        self.transport = transport
        _logger.debug("TEST Client write data")
        self.transport.write(BasicClient.data)  # type: ignore[union-attr]
        return

    def data_received(self, data):
        """Get Data received."""
        _logger.debug("TEST Client data received")
        BasicClient.received_data = data
        if BasicClient.done is not None:  # pragma: no cover
            BasicClient.done.set_result(True)

    def connection_lost(self, exc):
        """EOF received."""
        txt = f"TEST Client stream lost: {exc}"
        _logger.debug(txt)
        BasicClient.eof.set_result(True)

    def eof_received(self):
        """Accept other end terminates connection."""

    @classmethod
    def clear(cls):
        """Prepare for new round."""
        if BasicClient.transport:
            BasicClient.transport.close()
            BasicClient.transport = None
        BasicClient.data = None  # type: ignore[assignment]
        BasicClient.connected = None  # type: ignore[assignment]
        BasicClient.done = None  # type: ignore[assignment]
        BasicClient.received_data = None  # type: ignore[assignment]
        BasicClient.eof = None  # type: ignore[assignment]
        BasicClient.my_protocol = None  # type: ignore[attr-defined]


class TestAsyncioServer:
    """Unittest for the pymodbus.server.asyncio module.

    The scope of this test is the life-cycle management of the network
    connections and server objects.

    This test suite does not attempt to test any of the underlying protocol details
    """

    server: ModbusBaseServer | None = None
    task: Task | None = None
    loop: asyncio.AbstractEventLoop | None = None
    store: SimDevice | None = None
    context: Any = None

    @pytest.fixture(autouse=True)
    async def _setup_teardown(self):
        """Initialize the test environment by setting up a dummy store and context."""
        self.loop = asyncio.get_running_loop()
        self.context = SimDevice(
            0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)
        )
        yield

        # teardown
        if self.server is not None:
            await self.server.shutdown()
            self.server = None
        if self.task is not None:
            await asyncio.sleep(0.1)
            if not self.task.cancelled():  # pragma: no cover
                self.task.cancel()
                with suppress(CancelledError):
                    await self.task
                self.task = None
        BasicClient.clear()
        await asyncio.sleep(0.1)

    def handle_task(self, result):
        """Handle task exit."""
        with suppress(CancelledError):
            result = result.result()

    async def start_server(
        self,
        do_forever=True,
        do_serial=False,
        do_tls=False,
        do_udp=False,
        serv_addr=SERV_ADDR,
        **kwargs,
    ):
        """Handle setup and control of tcp server."""
        if do_tls:
            self.server = ModbusTlsServer(
                self.context,
                framer=FramerType.SOCKET,
                address=serv_addr,
                sslctx=generate_ssl(
                    True,
                    certfile=get_certificate("crt"),
                    keyfile=get_certificate("key"),
                ),
                **kwargs,
            )
        elif do_udp:
            self.server = ModbusUdpServer(
                self.context,
                framer=FramerType.SOCKET,
                address=serv_addr,
                **kwargs,
            )
        elif do_serial:
            self.server = ModbusSerialServer(
                self.context,
                framer=FramerType.RTU,
                port="/dev/ttyb",
                baudrate=19200,
            )
        else:
            self.server = ModbusTcpServer(
                self.context,
                framer=FramerType.SOCKET,
                address=serv_addr,
                **kwargs,
            )
        assert self.server
        if do_forever:
            self.task = asyncio.create_task(self.server.serve_forever())
            self.task.set_name("Run server")
            self.task.add_done_callback(self.handle_task)
            assert not self.task.cancelled()
            await asyncio.sleep(0.5)
            # TO BE FIXED await asyncio.wait_for(self.server.serving, timeout=0.1)
            if not do_udp:
                assert self.server.transport
        elif not do_udp:  # pylint: disable=confusing-consecutive-elif
            assert not self.server.transport
        assert isinstance(self.server.context, SimCore)
        assert self.server.context.devices[0].mcb.Identity.VendorName == "Pymodbus"
        await asyncio.sleep(0.1)

    async def connect_server(self):
        """Handle connect to server."""
        BasicClient.connected = asyncio.Future()
        BasicClient.done = asyncio.Future()
        BasicClient.eof = asyncio.Future()
        random_port = self.server.transport.sockets[0].getsockname()[  # type: ignore[union-attr, attr-defined]
            1
        ]  # get the random server port
        (
            BasicClient.transport,
            BasicClient.protocol,
        ) = await self.loop.create_connection(  # type: ignore[union-attr]
            BasicClient, host="127.0.0.1", port=random_port
        )
        await asyncio.wait_for(BasicClient.connected, timeout=0.1)
        await asyncio.sleep(0.1)

    async def test_async_start_server_no_loop(self):
        """Test that the modbus tcp asyncio server starts correctly."""
        await self.start_server(do_forever=False)

    async def test_async_start_server(self):
        """Test that the modbus tcp asyncio server starts correctly."""
        await self.start_server()

    async def test_async_tcp_server_serve_forever_twice(self):
        """Call on serve_forever() twice should result in a runtime error."""
        await self.start_server()
        with pytest.raises(RuntimeError):
            await self.server.serve_forever()  # type: ignore[union-attr]

    async def test_async_tcp_server_receive_data(self):
        """Test data sent on socket is received by internals - doesn't not process data."""
        BasicClient.data = b"\x01\x00\x00\x00\x00\x06\x01\x03\x00\x00\x00\x19"
        await self.start_server()
        with mock.patch(
            "pymodbus.framer.FramerSocket.handleFrame",
            new_callable=mock.Mock,
        ) as process:
            await self.connect_server()
            process.assert_called_once()
            assert process.call_args[0][0] == BasicClient.data

    async def test_async_tcp_server_roundtrip(self):
        """Test sending and receiving data on tcp socket."""
        expected_response = b"\x01\x00\x00\x00\x00\x05\x01\x03\x02\x00\x11"
        BasicClient.data = TEST_DATA  # device 1, read register
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data, expected_response

    async def test_async_tcp_server_read_count_above_limit(self):
        """An out-of-range read quantity must answer exception 0x03 on the wire."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x06\x01\x03\x00\x00\x00\x7e"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == b"\x00\x00\x00\x00\x00\x03\x01\x83\x03"

    async def test_async_tcp_server_write_coil_illegal_value(self):
        """A Write Single Coil value other than 0x0000 or 0xFF00 must answer 0x03."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x06\x01\x05\x00\x00\x00\x01"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == b"\x00\x00\x00\x00\x00\x03\x01\x85\x03"

    async def test_async_tcp_server_getclear_illegal_operation(self):
        """A Get/Clear Modbus Plus operation other than 3 or 4 must answer 0x03."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x06\x01\x08\x00\x15\x00\x05"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == b"\x00\x00\x00\x00\x00\x03\x01\x88\x03"

    async def test_async_tcp_server_reserved_function_code(self):
        """A function code reserved for exception responses must answer 0x01."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x04\x01\x81\x00\x00"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == b"\x00\x00\x00\x00\x00\x03\x01\x81\x01"

    async def test_async_tcp_server_reserved_function_code_one_byte(self):
        """A reserved function code with one data byte must answer 0x01, not echo the byte."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x03\x01\x81\x04"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == b"\x00\x00\x00\x00\x00\x03\x01\x81\x01"

    async def test_async_tcp_server_return_query_data(self):
        """Return Query Data must echo a data field longer than 2 bytes."""
        BasicClient.data = b"\x00\x00\x00\x00\x00\x08\x01\x08\x00\x00\xa5\x37\x12\x34"
        await self.start_server()
        await self.connect_server()
        await asyncio.wait_for(BasicClient.done, timeout=0.1)
        assert BasicClient.received_data == BasicClient.data

    async def test_async_server_trace_connect_disconnect(self):
        """Test connect/disconnect trace handler."""
        trace_connect = mock.Mock()
        await self.start_server()
        self.server.trace_connect = trace_connect  # type: ignore[union-attr]
        await self.connect_server()
        trace_connect.assert_called_once_with(True)
        trace_connect.reset_mock()

        BasicClient.transport.close()  # type: ignore[union-attr]
        await asyncio.sleep(0.2)  # so we have to wait a bit
        trace_connect.assert_called_once_with(False)

    async def test_async_tcp_server_connection_lost(self):
        """Test tcp stream interruption."""
        await self.start_server()
        await self.connect_server()

        BasicClient.transport.close()  # type: ignore[union-attr]
        await asyncio.sleep(0.2)  # so we have to wait a bit
        assert not self.server.reconnect_task  # type: ignore[union-attr]

    async def test_async_tcp_server_shutdown_connection(self):
        """Test server shutdown() while there are active TCP connections."""
        await self.start_server()
        await self.connect_server()

        # On Windows we seem to need to give this an extra chance to finish,
        # otherwise there ends up being an active connection at the assert.
        await asyncio.sleep(0.5)
        await self.server.shutdown()  # type: ignore[union-attr]

    async def test_async_tcp_server_no_device(self):
        """Test unknown device exception."""
        self.context = SimDevice(
            0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)
        )
        BasicClient.data = b"\x01\x00\x00\x00\x00\x06\x05\x03\x00\x00\x00\x01"
        await self.start_server()
        await self.connect_server()
        assert not BasicClient.eof.done()
        await self.server.shutdown()  # type: ignore[union-attr]
        self.server = None

    async def test_async_tcp_server_modbus_error(self):
        """Test sending garbage data on a TCP socket should drop the connection."""
        BasicClient.data = TEST_DATA
        await self.start_server()
        with mock.patch(
            "pymodbus.pdu.data_message.PDUreadHoldingRegisters.build_response",
            side_effect=NoSuchIdException,
        ):
            await self.connect_server()
            await asyncio.wait_for(BasicClient.done, timeout=0.1)

    async def open_clients(self, count, do_tls=False):
        """Open a number of client connections simultaneously."""
        sslctx = None
        if do_tls:
            sslctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            sslctx.check_hostname = False
            sslctx.verify_mode = ssl.CERT_NONE
        port = self.server.transport.sockets[0].getsockname()[1]  # type: ignore[union-attr, attr-defined]
        clients = await asyncio.gather(
            *[asyncio.open_connection(SERV_IP, port, ssl=sslctx) for _ in range(count)]
        )
        await asyncio.sleep(0.2)
        return clients

    @pytest.mark.parametrize("do_tls", [False, True])
    async def test_async_server_max_connections(self, do_tls):
        """Test connections above max_connections are refused."""
        response = b"\x01\x00\x00\x00\x00\x05\x01\x03\x02\x00\x11"
        events = []
        await self.start_server(
            do_tls=do_tls, max_connections=2, trace_connect=events.append
        )
        assert self.server
        clients = await self.open_clients(2, do_tls=do_tls)
        assert len(self.server.active_connections) == 2

        for reader, writer in await self.open_clients(3, do_tls=do_tls):
            with suppress(OSError):
                assert not await asyncio.wait_for(reader.read(), timeout=1)
            writer.close()
        assert len(self.server.active_connections) == 2
        assert events == [True, True]

        reader, writer = clients[0]
        writer.write(TEST_DATA)
        assert await asyncio.wait_for(reader.read(11), timeout=1) == response
        writer.close()
        await asyncio.sleep(0.2)
        assert len(self.server.active_connections) == 1
        clients[0] = (await self.open_clients(1, do_tls=do_tls))[0]
        assert len(self.server.active_connections) == 2
        for _, writer in clients:
            writer.close()

    @pytest.mark.parametrize(("limit", "active"), [(5, 5), (21, 20)])
    async def test_async_server_max_connections_burst(self, limit, active):
        """Test connections opened at the same time."""
        await self.start_server(max_connections=limit)
        assert self.server
        clients = await self.open_clients(20)
        assert len(self.server.active_connections) == active
        for _, writer in clients:
            writer.close()
        await asyncio.sleep(0.2)
        assert not self.server.active_connections

    async def test_async_tls_server_failed_handshake(self):
        """Test failed TLS handshakes do not use up max_connections."""
        await self.start_server(do_tls=True, max_connections=2)
        assert self.server
        for reader, writer in await self.open_clients(5):
            writer.write(b"this is not a TLS handshake")
            with suppress(OSError):
                await asyncio.wait_for(reader.read(), timeout=1)
            writer.close()
        await asyncio.sleep(0.2)
        assert not self.server.active_connections
        clients = await self.open_clients(2, do_tls=True)
        assert len(self.server.active_connections) == 2
        for _, writer in clients:
            writer.close()

    @pytest.mark.parametrize(
        ("args", "limit"),
        [
            ({}, 100),
            ({"do_tls": True}, 100),
            ({"do_udp": True}, 100),
            ({"max_connections": 1}, 1),
            ({"do_tls": True, "max_connections": 99}, 99),
            ({"do_udp": True, "max_connections": 3}, 3),
        ],
    )
    async def test_async_server_max_connections_param(self, args, limit):
        """Test the connection limit reaches the transport."""
        await self.start_server(do_forever=False, **args)
        assert self.server
        assert self.server.comm_params.max_connections == limit

    @pytest.mark.parametrize("args", [{}, {"do_tls": True}, {"do_udp": True}])
    @pytest.mark.parametrize("limit", [-1, 1001, 999999])
    async def test_async_server_illegal_max_connections(self, args, limit):
        """Test the connection limit is checked."""
        with pytest.raises(ParameterException):
            await self.start_server(do_forever=False, max_connections=limit, **args)

    @pytest.mark.parametrize("args", [{}, {"do_tls": True}])
    @pytest.mark.parametrize("silence", [0.0, 0.5, 600.0, 3600.0])
    async def test_async_server_max_silence_param(self, args, silence):
        """Test the silence limit reaches the transport."""
        await self.start_server(do_forever=False, max_silence=silence, **args)
        assert self.server
        assert self.server.comm_params.max_silence == silence

    async def test_async_server_max_silence_default_is_off(self):
        """Test a server without max_silence does not time connections out."""
        await self.start_server()
        assert self.server
        assert not self.server.comm_params.max_silence
        _, writer = (await self.open_clients(1))[0]
        handler = cast(
            ServerRequestHandler, next(iter(self.server.active_connections.values()))
        )
        assert handler.silence_task is None
        await asyncio.sleep(0.3)
        assert len(self.server.active_connections) == 1
        writer.close()

    @pytest.mark.parametrize("args", [{}, {"do_tls": True}])
    async def test_async_server_max_silence_closes_idle_connection(self, args):
        """Test a connection that never sends anything is closed."""
        await self.start_server(max_silence=1.0, **args)
        assert self.server
        _, writer = (await self.open_clients(1, do_tls=bool(args)))[0]
        assert len(self.server.active_connections) == 1

        await asyncio.sleep(1.2)
        assert not self.server.active_connections

        # The listener itself must survive and still answer a new client.
        reader, writer2 = (await self.open_clients(1, do_tls=bool(args)))[0]
        writer2.write(TEST_DATA)
        assert await asyncio.wait_for(reader.read(11), timeout=1) == bytes.fromhex(
            "0100000000050103020011"
        )
        writer2.close()
        writer.close()

    async def test_async_server_max_silence_restarts_on_a_request(self):
        """Test a request postpones the close by another max_silence."""
        response = bytes.fromhex("0100000000050103020011")
        await self.start_server(max_silence=1.0)
        assert self.server
        reader, writer = (await self.open_clients(1))[0]
        handler = cast(
            ServerRequestHandler, next(iter(self.server.active_connections.values()))
        )
        first = handler.last_request

        await asyncio.sleep(0.6)
        writer.write(TEST_DATA)
        assert await asyncio.wait_for(reader.read(11), timeout=1) == response
        assert handler.last_request > first
        # Without the restart the connection would be gone by now.
        await asyncio.sleep(0.6)
        assert len(self.server.active_connections) == 1

        await asyncio.sleep(1.2)
        assert not self.server.active_connections
        writer.close()

    async def test_async_server_max_silence_cancelled_when_client_leaves(self):
        """Test the timer is dropped when the client closes first."""
        await self.start_server(max_silence=5.0)
        assert self.server
        _, writer = (await self.open_clients(1))[0]
        handler = cast(
            ServerRequestHandler, next(iter(self.server.active_connections.values()))
        )
        assert handler.silence_task

        writer.close()
        await asyncio.sleep(0.2)
        assert not self.server.active_connections
        assert handler.silence_task is None

    async def test_async_udp_server_has_no_max_silence(self):
        """Test the udp server does not take a silence limit.

        One protocol object serves every peer of a udp server, so there is no idle
        connection to close - closing it would take the whole server down.
        """
        with pytest.raises(TypeError):
            await self.start_server(do_forever=False, do_udp=True, max_silence=1.0)

    @pytest.mark.parametrize("args", [{}, {"do_tls": True}])
    @pytest.mark.parametrize("silence", [-1.0, 3600.1, 999999.0, float("nan")])
    async def test_async_server_illegal_max_silence(self, args, silence):
        """Test a silence limit outside the range, NaN included, is rejected."""
        with pytest.raises(ParameterException):
            await self.start_server(do_forever=False, max_silence=silence, **args)

    # -----------------------------------------------------------------------#
    # Test ModbusTlsProtocol
    # -----------------------------------------------------------------------#
    async def test_async_start_tls_server_no_loop(self):
        """Test that the modbus tls asyncio server starts correctly."""
        with mock.patch.object(ssl.SSLContext, "load_cert_chain"):
            await self.start_server(do_tls=True, do_forever=False)
            assert self.server.context.devices[0].mcb.Identity.VendorName == "Pymodbus"  # type: ignore[union-attr]

    async def test_async_start_tls_server(self):
        """Test that the modbus tls asyncio server starts correctly."""
        with mock.patch.object(ssl.SSLContext, "load_cert_chain"):
            await self.start_server(do_tls=True)
            assert self.server.context.devices[0].mcb.Identity.VendorName == "Pymodbus"  # type: ignore[union-attr]

    async def test_async_tls_server_serve_forever_twice(self):
        """Call on serve_forever() twice should result in a runtime error."""
        with mock.patch.object(ssl.SSLContext, "load_cert_chain"):
            await self.start_server(do_tls=True)
            with pytest.raises(RuntimeError):
                await self.server.serve_forever()  # type: ignore[union-attr]

    async def test_async_start_udp_server_no_loop(self):
        """Test that the modbus udp asyncio server starts correctly."""
        await self.start_server(do_udp=True, do_forever=False)
        assert self.server.context.devices[0].mcb.Identity.VendorName == "Pymodbus"  # type: ignore[union-attr]
        assert not self.server.transport  # type: ignore[union-attr]

    async def test_async_start_udp_server(self):
        """Test that the modbus udp asyncio server starts correctly."""
        await self.start_server(do_udp=True)
        assert self.server.context.devices[0].mcb.Identity.VendorName == "Pymodbus"  # type: ignore[union-attr]
        assert self.server.transport  # type: ignore[union-attr]

    async def test_async_udp_server_serve_forever_close(self):
        """Test StarAsyncUdpServer serve_forever() method."""
        await self.start_server(do_udp=True)
        await self.server.shutdown()  # type: ignore[union-attr]
        self.server = None

    async def test_async_udp_server_serve_forever_twice(self):
        """Call on serve_forever() twice should result in a runtime error."""
        await self.start_server(do_udp=True)
        with pytest.raises(RuntimeError):
            await self.server.serve_forever()  # type: ignore[union-attr]

    async def test_async_udp_server_exception(self):
        """Test sending garbage data on a TCP socket should drop the connection."""
        BasicClient.data = b"\xff\xff\xff\xff\xff\xff\xff\xff"
        BasicClient.connected = asyncio.Future()
        BasicClient.done = asyncio.Future()
        await self.start_server(do_udp=True)
        with mock.patch(
            "pymodbus.framer.FramerSocket.handleFrame",
            new_callable=lambda: mock.Mock(side_effect=Exception),
        ):
            # get the random server port pylint: disable=protected-access
            random_port = self.server.transport._sock.getsockname()[1]  # type: ignore[union-attr,attr-defined]
            _, _ = await self.loop.create_datagram_endpoint(  # type: ignore[union-attr]
                BasicClient, remote_addr=("127.0.0.1", random_port)
            )
            await asyncio.wait_for(BasicClient.connected, timeout=0.1)
            assert not BasicClient.done.done()

    async def test_async_serial_server(self):
        """Check instantiate serial server."""
        await self.start_server(do_forever=False, do_serial=True)

    @pytest.mark.skipif(os.name == "nt", reason="No pty on Windows")
    async def test_serial_server_reopens_port(self, tmp_path):
        """Test the server answers again, when the port was away and is back."""
        port = tmp_path / "tty"
        self.server = ModbusSerialServer(self.context, port=str(port))
        for _ in range(2):
            device, slave = os.openpty()
            port.symlink_to(os.ttyname(slave))
            async with asyncio.timeout(5):
                if not self.task:
                    self.task = asyncio.create_task(self.server.serve_forever())
                while not self.server.is_active():
                    await asyncio.sleep(0.1)
            os.write(device, bytes.fromhex("000300000001 85db"))
            await asyncio.to_thread(select.select, [device], [], [], 2)
            os.set_blocking(device, False)
            assert os.read(device, 100) == bytes.fromhex("0003020011 4588")
            port.unlink()
            os.close(slave)
            os.close(device)
            async with asyncio.timeout(5):
                while self.server.is_active():
                    await asyncio.sleep(0.1)
