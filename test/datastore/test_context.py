"""Test datastore context."""

import pytest

from pymodbus import ExcCodes, ModbusControlBlock
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSimulatorContext,
)


class TestContextDataStore:
    """Unittest for the pymodbus.datastore.remote module."""

    async def test_datastore_device_Values(self):
        """Test ModbusDeviceContext."""
        ModbusDeviceContext()

    async def test_datastore_device_not_ok(self):
        """Test ModbusDeviceContext."""
        block = ModbusSequentialDataBlock(1, [17] * 16)
        ModbusDeviceContext(di=block, co=block, hr=block, ir=block)

    def test_datastore_server(self):
        """Test ModbusServerContext."""
        dev = ModbusServerContext(devices=ModbusDeviceContext())
        str(dev)
        dev = ModbusServerContext(devices=ModbusDeviceContext())
        dev = ModbusServerContext(devices=ModbusDeviceContext(), single=False)
        dev = ModbusServerContext(devices={1: ModbusDeviceContext()}, single=False)
        with pytest.raises(TypeError):
            ModbusServerContext()

    def test_datastore_server_ids(self):
        """Test ModbusServerContext."""
        srv = ModbusServerContext(devices=ModbusDeviceContext())
        assert isinstance(srv.dev_ids, list)

    async def test_datastore_build(self):
        """Test ModbusServerContext."""
        block = ModbusSequentialDataBlock(1, 17)
        dev = ModbusDeviceContext(di=block, co=block, hr=block, ir=block)
        srv = ModbusServerContext(devices={1: dev}, single=False)
        assert srv.dev_ids == [1]
        await srv.async_setValues(1, 0x05, 0, [1])
        assert await srv.async_getValues(1, 0x03, 0) == ExcCodes.DEVICE_BUSY
        assert await srv.async_getValues(15, 0, 0) == ExcCodes.DEVICE_BUSY
        assert await srv.async_setValues(1, 0x03, 0, [1]) == ExcCodes.DEVICE_BUSY
        assert await srv.async_setValues(15, 0, 0, [1]) == ExcCodes.DEVICE_BUSY

    async def test_datastore_build2(self):
        """Test ModbusServerContext."""
        ModbusServerContext(devices=ModbusDeviceContext(), single=True)

    async def test_datastore_server_device_id(self):
        """Test ModbusServerContext."""
        block = ModbusSequentialDataBlock(1, [17] * 16)
        dev = ModbusDeviceContext(di=block, co=block, hr=block, ir=block)
        srv = ModbusServerContext(devices={1: dev}, single=False)
        assert srv.dev_ids == [1]
        await srv.async_setValues(1, 0x05, 0, [1])
        assert await srv.async_getValues(1, 0x03, 0) == ExcCodes.DEVICE_BUSY
        assert await srv.async_getValues(15, 0, 0) == ExcCodes.DEVICE_BUSY

    async def test_datastore_server_device_id_0(self):
        """Test ModbusServerContext."""
        block = ModbusSequentialDataBlock(1, [17] * 16)
        dev = ModbusDeviceContext(di=block, co=block, hr=block, ir=block)
        srv = ModbusServerContext(devices={0: dev}, single=False)
        await srv.async_getValues(15, 0x03, 0)

    async def test_datastore_server_get_device_id(self):
        """Test ModbusServerContext."""
        block = ModbusSequentialDataBlock(1, [17] * 16)
        dev = ModbusDeviceContext(di=block, co=block, hr=block, ir=block)
        srv = ModbusServerContext(devices={0: dev, 1: dev}, single=False)
        assert srv.get_device_ids(0) == [0]
        assert srv.get_device_ids(1) == [1]
        assert srv.get_device_ids(5) == [0]
        srv = ModbusServerContext(devices={1: dev}, single=False)
        assert srv.get_device_ids(0) == [1]
        assert srv.get_device_ids(1) == [1]
        assert srv.get_device_ids(5) is None

    def test_getmcb_creates_the_device_block_once(self):
        """A device without a block gets one, and the same one every time."""
        dev = ModbusDeviceContext()
        dev.simdevice.mcb = None
        srv = ModbusServerContext(devices={1: dev}, single=False)
        block = srv.getMCB(1)
        assert isinstance(block, ModbusControlBlock)
        assert srv.getMCB(1) is block
        assert dev.simdevice.mcb is block

    def test_getmcb_keeps_a_block_on_the_old_simulator(self):
        """The deprecated simulator has no SimDevice, so it carries its own."""
        sim = ModbusSimulatorContext(None, None)
        srv = ModbusServerContext(devices=sim, single=True)
        block = srv.getMCB(0)
        assert isinstance(block, ModbusControlBlock)
        assert srv.getMCB(0) is block
        assert sim.mcb is block
