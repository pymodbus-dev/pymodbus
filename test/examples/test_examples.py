"""Test example server/client async.

This is a thorough test of the clientexamples.

"""

import asyncio
from threading import Thread
from time import sleep
from unittest import mock

import pytest

from examples.client_async import run_a_few_calls, run_async_client, setup_async_client
from examples.client_async_calls import async_template_call
from examples.client_async_calls import main as main_client_async_calls
from examples.client_calls import main as main_client_calls
from examples.client_calls import template_call
from examples.custom_msg import main as main_custom_client
from examples.datastore_simulator_share import main as main_datastore_simulator_share3
from examples.frame_generator import run_frame_generator
from examples.heatpump import main as run_heatpump
from examples.message_parser import main as main_parse_messages
from examples.package_test_tool import run_test as run_package_tool
from examples.server_async import setup_server
from examples.server_datamodel import main as run_main_datamodel
from examples.server_hook import main as main_hook_server
from examples.server_sync import run_sync_server
from examples.server_updating import main as main_updating_server
from examples.simple_async_client import run_async_simple_client
from examples.simple_sync_client import run_sync_simple_client
from examples.simulator import run_simulator as run_simulator3
from pymodbus.client import ModbusTcpClient, ModbusUdpClient
from pymodbus.exceptions import ModbusException
from pymodbus.pdu import PDUexception
from pymodbus.server import ServerAsyncStop, ServerStop


class TestExamples:
    """Test examples."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[index, name-defined]
        return base_ports[__class__.__name__]  # type: ignore[index, name-defined]

    @pytest.mark.parametrize("framer", ["socket", "rtu", "ascii"])
    def test_message_parser(self, framer):
        """Test message parser."""
        main_parse_messages(["--framer", framer, "-m", "000100000006010100200001"])
        main_parse_messages(["--framer", framer, "-m", "00010000000401010101"])

    async def test_updating_server(self, use_port, use_host):
        """Test server server updating."""
        cmdargs = ["--port", str(use_port), "--host", use_host]
        task = asyncio.create_task(main_updating_server(cmdline=cmdargs))
        task.set_name("run main_updating_server")
        await asyncio.sleep(0.1)
        client = setup_async_client(cmdline=cmdargs)
        await run_async_client(client, modbus_calls=run_a_few_calls)
        await asyncio.sleep(10)
        await ServerAsyncStop()
        await asyncio.sleep(0.1)
        task.cancel()
        await task

    async def test_hook_server(self, use_port, use_host):
        """Test server server hooks."""
        cmdargs = ["--port", str(use_port), "--host", use_host]
        task = asyncio.create_task(main_hook_server(cmdline=cmdargs))
        task.set_name("run main_hook_server")
        await asyncio.sleep(0.1)
        client = setup_async_client(cmdline=cmdargs)
        await run_async_client(client, modbus_calls=run_a_few_calls)
        await asyncio.sleep(0.1)
        await ServerAsyncStop()
        await asyncio.sleep(0.1)
        task.cancel()
        await task

    async def test_datastore_simulator_share(self, use_port, use_host):
        """Test server simulator."""
        cmdargs = ["--port", str(use_port), "--host", use_host]
        task = asyncio.create_task(main_datastore_simulator_share3(cmdline=cmdargs))
        task.set_name("run main_datastore_simulator3")
        await asyncio.sleep(0.1)
        testclient = setup_async_client(cmdline=cmdargs)
        await run_async_client(testclient, modbus_calls=run_a_few_calls)
        await asyncio.sleep(0.1)
        await ServerAsyncStop()
        await asyncio.sleep(0.1)
        task.cancel()
        await task

    async def test_simulator3(self):
        """Run simulator3 server/client."""
        # Awaiting fix, missing stop of task.
        await run_simulator3()

    def test_server_datamodel(self):
        """Run different simulator configurations."""
        run_main_datamodel()

    async def test_package_tool(self):
        """Run package test tool."""
        await run_package_tool()

    async def test_heatpump(self, use_port):
        """Test client with custom message."""
        await run_heatpump(cmdline=["-p", str(use_port), "-t", "5"])

    def test_frame_generator_example(self, capsys):
        """Exercise the example with known Modbus frames."""
        run_frame_generator()
        output = capsys.readouterr().out
        assert "PDUreadCoils-request" in output
        assert "PDUreadHoldingRegisters-response" in output


@pytest.mark.parametrize(
    ("use_comm", "use_framer"),
    [
        ("tcp", "socket"),
        ("tcp", "rtu"),
        ("tls", "socket"),
        ("udp", "socket"),
        ("udp", "rtu"),
        ("serial", "rtu"),
    ],
)
class TestAsyncExamples:
    """Test examples."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[index, name-defined]
        return base_ports[__class__.__name__]  # type: ignore[index, name-defined]

    async def test_client_async_calls(self, mock_server):
        """Test client_async_calls."""
        await main_client_async_calls(cmdline=mock_server)

    async def test_client_async_calls_errors(self, mock_server):
        """Test client_async_calls."""
        client = setup_async_client(cmdline=mock_server)
        client.read_coils = mock.AsyncMock(side_effect=ModbusException("test"))  # type: ignore[method-assign]
        with pytest.raises(ModbusException):
            await run_async_client(client, modbus_calls=async_template_call)
        client.close()
        client.read_coils = mock.AsyncMock(  # type: ignore[method-assign]
            return_value=PDUexception(0, 0x05, 0x10)
        )  # type: ignore[method-assign]
        with pytest.raises(ModbusException):
            await run_async_client(client, modbus_calls=async_template_call)
        client.close()

    async def test_client_calls_errors(self, mock_server):
        """Test client_calls."""
        client = setup_async_client(cmdline=mock_server)
        client.read_coils = mock.Mock(side_effect=ModbusException("test"))  # type: ignore[method-assign]
        with pytest.raises(ModbusException):
            await run_async_client(client, modbus_calls=async_template_call)
        client.close()
        client.read_coils = mock.Mock(  # type: ignore[method-assign]
            return_value=PDUexception(0, 0x05, 0x10)
        )  # type: ignore[method-assign]
        with pytest.raises(ModbusException):
            await run_async_client(client, modbus_calls=template_call)
        client.close()

    async def test_custom_msg(self, use_comm, use_port, use_framer, use_host):
        """Test client with custom message."""
        _ = use_framer
        if use_comm != "tcp":
            return
        await main_custom_client(port=use_port, host=use_host)

    async def test_async_simple_client(
        self, use_comm, use_port, use_framer, mock_server, use_host
    ):
        """Run simple async client."""
        _cmdline = mock_server
        if use_comm == "tls":
            return
        if use_comm == "udp" and use_framer == "rtu":
            return
        if use_comm == "serial":
            use_port = f"socket://{use_host}:{use_port}"
        await run_async_simple_client(use_comm, use_host, use_port, framer=use_framer)


@pytest.mark.parametrize("use_host", ["localhost"])
@pytest.mark.parametrize(
    ("use_comm", "use_framer", "run_async"),
    [
        ("tcp", "socket", True),
        ("tcp", "socket", False),
        ("tcp", "rtu", True),
        ("tcp", "rtu", False),
        # awaiting fix: ("tls", "socket", None),
        ("udp", "socket", True),
        ("udp", "socket", False),
        ("udp", "rtu", True),
        ("udp", "rtu", False),
        ("serial", "rtu", None),
    ],
)
class TestSyncExamples:
    """Test examples."""

    @pytest.fixture(name="use_port")
    @staticmethod
    def get_port_in_class(base_ports):
        """Return next port."""
        base_ports[__class__.__name__] += 1  # type: ignore[index, name-defined]
        return base_ports[__class__.__name__]  # type: ignore[index, name-defined]

    @pytest.fixture(autouse=True)
    @staticmethod
    def select_implementation(use_comm, run_async):
        """Run the tcp/udp client on the async client and on the old sync code."""
        if run_async is None:
            yield
            return
        client_class = ModbusTcpClient if use_comm == "tcp" else ModbusUdpClient
        with mock.patch.object(client_class, "_run_async", run_async):
            yield

    def test_client_calls(self, mock_clc, mock_cls):
        """Test client_calls."""
        server_args = setup_server(cmdline=mock_cls)
        thread = Thread(target=run_sync_server, args=(server_args,))
        thread.daemon = True
        thread.start()
        sleep(1)
        main_client_calls(cmdline=mock_clc)
        ServerStop()

    def test_sync_simple_client(
        self, use_framer, use_comm, use_host, use_port, mock_cls
    ):
        """Run simple async client."""
        server_args = setup_server(cmdline=mock_cls)
        thread = Thread(target=run_sync_server, args=(server_args,))
        thread.daemon = True
        thread.start()
        sleep(1)
        if use_comm == "serial":
            use_port = f"socket://{use_host}:{use_port}"
        run_sync_simple_client(use_comm, use_host, use_port, framer=use_framer)
        ServerStop()
