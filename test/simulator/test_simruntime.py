"""Test SimCore."""

import pytest

from pymodbus import ModbusControlBlock
from pymodbus.constants import ExcCodes
from pymodbus.simulator import DataType, SimData, SimDevice
from pymodbus.simulator.simruntime import SimRuntime


class TestSimRuntime:
    """Test simulator runtime component."""

    async def my_action(
        self,
        function_code,
        _start_address,
        _address,
        _count,
        _reg_count,
        current_registers,
        set_values,
    ):
        """Run action."""
        if function_code in {1, 3}:
            current_registers[1] = 17
        if function_code in {2, 4}:
            return ExcCodes.ILLEGAL_ADDRESS
        elif function_code == 15:
            set_values[0] = False
        elif function_code == 16:
            set_values[0] = 17

    sd_block = (
        [
            SimData(0, values=[14], datatype=DataType.BITS),
            SimData(16, values=[15], readonly=True, datatype=DataType.BITS),
            SimData(32, values=[16], datatype=DataType.BITS),
        ],
        [
            SimData(0, values=[14], datatype=DataType.BITS),
            SimData(16, values=[15], readonly=True, datatype=DataType.BITS),
            SimData(32, values=[16], datatype=DataType.BITS),
        ],
        [
            SimData(0, values=[14], datatype=DataType.REGISTERS),
            SimData(1, values=[15], readonly=True, datatype=DataType.REGISTERS),
            SimData(2, values=[16], datatype=DataType.REGISTERS),
        ],
        [
            SimData(0, values=[14], datatype=DataType.REGISTERS),
            SimData(1, values=[15], readonly=True, datatype=DataType.REGISTERS),
            SimData(2, values=[16], datatype=DataType.REGISTERS),
        ],
    )
    sd_shared = [
        SimData(0, datatype=DataType.REGISTERS, values=[14]),
        SimData(1, readonly=True, datatype=DataType.REGISTERS, values=[15]),
        SimData(2, datatype=DataType.REGISTERS, values=[16]),
    ]
    block_ids = {1: "c", 2: "d", 3: "h", 4: "i", 15: "c", 16: "h"}

    def test_simruntime_instanciate(self):
        """Test that simdata can be objects."""
        SimRuntime(SimDevice(0, self.sd_block))
        SimRuntime(SimDevice(0, self.sd_shared))
        SimRuntime(SimDevice(0, self.sd_block, mcb=ModbusControlBlock()))

    @pytest.mark.parametrize("block", [False, True])
    @pytest.mark.parametrize("fc", range(1, 25))
    async def test_simruntime_fc(self, fc, block):
        """Test that simdata can be objects."""
        sd = SimDevice(1, simdata=(self.sd_block if block else self.sd_shared))
        rt = SimRuntime(sd)
        if fc in (1, 2, 3, 4, 5, 6, 15, 16, 22, 23):
            ret = await rt.get_block(fc, 1, 1, None)
            assert not isinstance(ret, ExcCodes)
        else:
            with pytest.raises(AttributeError):
                await rt.get_block(fc, 1, 1, None)

    @pytest.mark.parametrize("block", [True, False])
    @pytest.mark.parametrize(
        ("fc", "values", "expect"),
        [
            (1, None, [14, 17, 16, 0]),
            (3, None, [14, 17, 16, 0]),
            (4, None, -1),
            (2, None, -1),
            (15, [True, False], [12, 15, 16, 0]),
            (16, [12], [17, 15, 16, 0]),
        ],
    )
    async def test_simruntime_action(self, block, fc, values, expect):
        """Test that simdata can be objects."""
        rt = SimRuntime(
            SimDevice(
                1,
                action=self.my_action,
                simdata=(self.sd_block if block else self.sd_shared),
            )
        )
        block_id = self.block_ids[fc] if block else "x"
        count = len(values) if values else 2
        ret = await rt.get_block(fc, 0, count, values)
        if expect == -1:
            assert ret == ExcCodes.ILLEGAL_ADDRESS
        else:
            assert rt.block[block_id][2] == expect

    @pytest.mark.parametrize("bit_addressing", [None, False, True])
    @pytest.mark.parametrize(
        ("fc", "count", "reg_count", "reg_count_bit"),
        [
            (1, 1, 1, 1),
            (1, 16, 1, 2),
            (1, 20, 2, 2),
            (2, 20, 2, 2),
            (3, 3, 3, 3),
            (4, 3, 3, 3),
            (5, 1, 1, 1),
            (15, 20, 2, 2),
            (16, 3, 3, 3),
        ],
    )
    async def test_simruntime_action_count(
        self, bit_addressing, fc, count, reg_count, reg_count_bit
    ):
        """Test that action gets both the request count and the register count."""
        calls = []

        async def my_action(_fc, _start, address, count, reg_count, _regs, _values):
            """Run action."""
            calls.append((address, count, reg_count))

        regs = [SimData(0, count=4, datatype=DataType.REGISTERS)]
        bits = [SimData(0, count=4, datatype=DataType.BITS)]
        rt = SimRuntime(
            SimDevice(
                1,
                action=my_action,
                simdata=(bits, bits, regs, regs) if bit_addressing is None else regs,
                use_bit_addressing=bit_addressing,
            )
        )
        if fc in {5, 15}:
            assert await rt.async_setValues(fc, 1, [True] * count) is None
        elif fc == 16:
            assert await rt.async_setValues(fc, 1, [17] * count) is None
        else:
            assert not isinstance(await rt.async_getValues(fc, 1, count), ExcCodes)
        # Bit addressing starts at bit 1, so 16 bits touch 2 registers.
        expect = reg_count if bit_addressing is False else reg_count_bit
        assert calls == [(1, count, expect)]

    @pytest.mark.parametrize("block", [True, False])
    @pytest.mark.parametrize(
        ("fc", "addr", "count", "values", "expect"),
        [
            (1, 0, 2, None, [False, True]),
            (1, 0, 17, None, [False] + [True] * 3 + [False] * 12 + [True]),
            (2, 0, 2, None, [False, True]),
            (3, 0, 2, None, [14, 15]),
            (4, 0, 2, None, [14, 15]),
            (15, 0, 2, [True, False], [True, False]),
            (16, 0, 1, [12], [12]),
            (99, 0, 2, None, AttributeError),
            (3, 15, 2, None, ExcCodes.ILLEGAL_ADDRESS),
            (3, 2, 2, None, ExcCodes.ILLEGAL_ADDRESS),
            (16, 2, 2, [12, 12], ExcCodes.ILLEGAL_ADDRESS),
            (16, 1, 1, [12], ExcCodes.ILLEGAL_ADDRESS),
            (1, 64, 2, None, ExcCodes.ILLEGAL_ADDRESS),
            (15, 48, 17, [True] * 17, ExcCodes.ILLEGAL_ADDRESS),
        ],
    )
    async def test_simruntime_block(self, block, fc, addr, count, values, expect):
        """Test that simdata can be objects."""
        rt = SimRuntime(
            SimDevice(1, simdata=(self.sd_block if block else self.sd_shared))
        )
        if not isinstance(expect, list) and expect in {AttributeError}:
            with pytest.raises(expect):
                await rt.get_block(fc, addr, count, values)
        else:
            ret = await rt.get_block(fc, addr, count, values)
            assert ret == expect

    async def test_simruntime_getValues(self):
        """Test that simdata can be objects."""
        sd = SimDevice(0, simdata=SimData(10, values=15, datatype=DataType.REGISTERS))
        rt = SimRuntime(sd)
        result = await rt.async_getValues(0x03, 10, 1)
        assert result == [15]
        result = await rt.async_getValues(0x03, 8, 1)
        assert isinstance(result, ExcCodes)
        result = await rt.async_getValues(0x03, 9, 1)
        assert isinstance(result, ExcCodes)
        result = await rt.async_getValues(0x03, 11, 1)
        assert isinstance(result, ExcCodes)
        result = await rt.async_getValues(0x03, 12, 1)
        assert isinstance(result, ExcCodes)
        result = await rt.async_getValues(0x03, 15, 1)
        assert isinstance(result, ExcCodes)

    async def test_simruntime_setValues(self):
        """Test that simdata can be objects."""
        sd = SimDevice(0, simdata=SimData(10, values=15, datatype=DataType.REGISTERS))
        rt = SimRuntime(sd)
        result = await rt.async_setValues(0x03, 10, [1])
        assert not result
        result2 = await rt.async_getValues(0x03, 10, 1)
        assert result2 == [1]
        result3 = await rt.async_setValues(0x03, 15, [1])
        assert isinstance(result3, ExcCodes)

    async def test_simruntime_getMCB(self):
        """Test that simdata can be objects."""
        sd = SimDevice(0, simdata=SimData(10, values=15, datatype=DataType.REGISTERS))
        rt = SimRuntime(sd)
        result = await rt.async_setValues(0x03, 10, [1])
        assert not result
        result2 = await rt.async_getValues(0x03, 10, 1)
        assert result2 == [1]
        result3 = await rt.async_setValues(0x03, 15, [1])
        assert isinstance(result3, ExcCodes)
        mcb = rt.getMCB()
        assert mcb
        assert isinstance(mcb, ModbusControlBlock)

    @pytest.mark.parametrize("values", [(1, 2, 3), range(1, 4), [1, 2, 3]])
    async def test_simruntime_setValues_sequence(self, values):
        """Test a sequence that is not a list is stored value by value."""
        sd = SimDevice(
            0, simdata=SimData(10, values=[0] * 6, datatype=DataType.REGISTERS)
        )
        rt = SimRuntime(sd)
        assert not await rt.async_setValues(0x10, 11, values)
        assert await rt.async_getValues(0x03, 10, 6) == [0, 1, 2, 3, 0, 0]

    async def test_simruntime_setValues_bit_sequence(self):
        """Test a tuple of bits is stored bit by bit."""
        rt = SimRuntime(SimDevice(1, simdata=self.sd_block))
        before = await rt.async_getValues(1, 0, 16)
        assert isinstance(before, list)
        assert not await rt.async_setValues(15, 4, (True, False, True))
        expect = [*before[:4], True, False, True, *before[7:]]
        assert await rt.async_getValues(1, 0, 16) == expect

    async def test_simruntime_shared_bits_register_addressing(self):
        """Test coil address = register address when use_bit_addressing=False."""
        rt = SimRuntime(
            SimDevice(1, simdata=SimData(200, values=1, datatype=DataType.REGISTERS))
        )
        assert await rt.async_getValues(1, 200, 16) == [True] + [False] * 15
        assert not await rt.async_setValues(15, 200, [False, True])
        assert await rt.async_getValues(3, 200, 1) == [2]

    @pytest.mark.parametrize(
        "simdata",
        [
            [],
            ([], [], [SimData(0, values=7, datatype=DataType.REGISTERS)], []),
        ],
    )
    async def test_simruntime_empty_block(self, simdata):
        """Test addresses in an empty block give an exception response."""
        rt = SimRuntime(SimDevice(1, simdata=simdata))
        for func_code in (1, 2, 4):
            assert await rt.async_getValues(func_code, 0, 1) == ExcCodes.ILLEGAL_ADDRESS
        if simdata:
            assert await rt.async_getValues(3, 0, 1) == [7]
        else:
            assert await rt.async_getValues(3, 0, 1) == ExcCodes.ILLEGAL_ADDRESS

    @pytest.mark.parametrize(
        ("address", "values", "changed"),
        [
            (0, [False], True),
            (4, [False] * 4, True),
            (8, [False], False),
            (6, [False] * 4, False),
            (11, [False] * 2, False),
            (12, [False], True),
        ],
    )
    async def test_simruntime_readonly_coils(self, address, values, changed):
        """Test readonly coils in a non-shared block cannot be written."""
        coils = [
            SimData(0, values=[True] * 8, datatype=DataType.BITS),
            SimData(8, values=[True] * 4, readonly=True, datatype=DataType.BITS),
            SimData(12, values=[True] * 4, datatype=DataType.BITS),
        ]
        rt = SimRuntime(SimDevice(1, simdata=(coils, [], [], [])))
        result = await rt.async_setValues(15, address, values)
        assert result == (None if changed else ExcCodes.ILLEGAL_ADDRESS)
        expect = [True] * 16
        if changed:
            expect[address : address + len(values)] = values
        assert await rt.async_getValues(1, 0, 16) == expect

    @pytest.mark.parametrize("func_code", [1, 2])
    @pytest.mark.parametrize(
        ("address", "count", "defined"),
        [
            (3, 4, True),
            (40, 1, True),
            (2, 1, False),
            (0, 8, False),
            (6, 2, False),
            (20, 1, False),
            (41, 1, False),
        ],
    )
    async def test_simruntime_undefined_bits(self, func_code, address, count, defined):
        """Test bits not defined in a non-shared block give an exception response."""
        bits = [
            SimData(3, values=[True] * 4, datatype=DataType.BITS),
            SimData(40, values=True, datatype=DataType.BITS),
        ]
        rt = SimRuntime(SimDevice(1, simdata=(bits, bits, [], [])))
        expect = [True] * count if defined else ExcCodes.ILLEGAL_ADDRESS
        assert await rt.async_getValues(func_code, address, count) == expect
