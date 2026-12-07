"""Test server asyncio."""

from typing import cast
from unittest import mock

import pytest

from pymodbus.datastore import ModbusDeviceContext, ModbusServerContext
from pymodbus.exceptions import ParameterException
from pymodbus.framer import FramerType
from pymodbus.pdu.data_message import PDUreadHoldingRegisters
from pymodbus.server import ModbusBaseServer
from pymodbus.simulator import DataType, SimData, SimDevice
from pymodbus.transport import CommParams, CommType


class TestBaseServer:
    """Test for the pymodbus.server.startstop module."""

    @pytest.fixture
    async def baseserver(self):
        """Fixture to provide base_server."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
            ),
            ModbusServerContext(devices=ModbusDeviceContext()),
            False,
            False,
            None,
            FramerType.SOCKET,
            None,
            None,
            None,
            [PDUreadHoldingRegisters],
        )
        return server

    async def test_base(self, baseserver):
        """Test __init__."""

    async def test_base_simcore(self):
        """Test __init___ with SimCore."""
        ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
            ),
            SimDevice(0, SimData(0)),
            False,
            False,
            None,
            FramerType.SOCKET,
            None,
            None,
            None,
            [PDUreadHoldingRegisters],
        )

    async def test_base_framer(self):
        """Test __init___ with SimCore."""
        with pytest.raises(TypeError):
            ModbusBaseServer(
                CommParams(
                    comm_type=CommType.TCP,
                    comm_name="server_listener",
                    reconnect_delay=0.0,
                    reconnect_delay_max=0.0,
                    timeout_connect=0.0,
                ),
                SimDevice(0, SimData(0)),
                False,
                False,
                None,
                cast(FramerType, "dummy"),
                None,
                None,
                None,
                [PDUreadHoldingRegisters],
            )

    async def test_base_getValues(self):
        """Test __init___ with SimCore."""
        bs = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
            ),
            SimDevice(0, SimData(0, values=15, datatype=DataType.REGISTERS)),
            False,
            False,
            None,
            FramerType.SOCKET,
            None,
            None,
            None,
            [PDUreadHoldingRegisters],
        )
        result = await bs.async_getValues(0, 0x03, 0)
        assert result == [15]
        with pytest.raises(TypeError):
            await bs.async_getValues(0, 0x03, 15)

    async def test_base_setValues(self):
        """Test __init___ with SimCore."""
        bs = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
            ),
            SimDevice(1, SimData(1, values=15, datatype=DataType.REGISTERS)),
            False,
            False,
            None,
            FramerType.SOCKET,
            None,
            None,
            None,
            [PDUreadHoldingRegisters],
        )
        await bs.async_setValues(1, 0x10, 1, [1])
        result = await bs.async_getValues(1, 0x03, 1)
        assert result == [1]
        with pytest.raises(TypeError):
            await bs.async_setValues(1, 0x10, 15, [1])

    async def test_base_serve_forever1(self, baseserver):
        """Test serve_forever."""
        baseserver.listen = mock.AsyncMock(return_value=None)
        with pytest.raises(RuntimeError):
            await baseserver.serve_forever()

    async def test_base_serve_forever2(self, baseserver):
        """Test serve_forever."""
        baseserver.listen = mock.AsyncMock(return_value=True)
        await baseserver.serve_forever(background=True)
        baseserver.serving.set_result(True)
        await baseserver.serve_forever()

    async def test_base_connected(self, baseserver):
        """Test serve_forever."""
        with pytest.raises(RuntimeError):
            baseserver.callback_connected()

    async def test_base_disconnected(self, baseserver):
        """Test serve_forever."""
        with pytest.raises(RuntimeError):
            baseserver.callback_disconnected(None)

    async def test_base_data(self, baseserver):
        """Test serve_forever."""
        with pytest.raises(RuntimeError):
            baseserver.callback_data(None)

    async def test_base_old_context(self):
        """Test serve_forever."""
        context = ModbusServerContext(devices=ModbusDeviceContext())
        context.simdevices = []
        with pytest.raises(ParameterException):
            ModbusBaseServer(
                CommParams(
                    comm_type=CommType.TCP,
                    comm_name="server_listener",
                    reconnect_delay=0.0,
                    reconnect_delay_max=0.0,
                    timeout_connect=0.0,
                ),
                context,
                False,
                False,
                None,
                FramerType.SOCKET,
                None,
                None,
                None,
                [PDUreadHoldingRegisters],
            )
