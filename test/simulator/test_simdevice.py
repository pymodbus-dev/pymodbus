"""Test SimDevice."""

from typing import cast

import pytest

from pymodbus import (
    DataType,
    ModbusControlBlock,
    ModbusDeviceIdentification,
    SimData,
    SimDevice,
)
from pymodbus.simulator.simdevice import SimRegs
from pymodbus.simulator.simutils import SimUtils


class TestSimDevice:
    """Test simulator device config."""

    async def my_action(
        self,
        _function_code: int,
        _start_address: int,
        _address: int,
        _count: int,
        _reg_count: int,
        _current_registers: list[int],
        _set_values: list[int] | list[bool] | None,
    ):
        """Run action."""

    def my_sync_action(
        self,
        _function_code: int,
        _start_address: int,
        _address: int,
        _count: int,
        _reg_count: int,
        _current_registers: list[int],
        _set_values: list[int] | list[bool] | None,
    ):
        """Run action."""

    simdata1 = SimData(0, datatype=DataType.INT16, values=15)
    simdata2 = SimData(1, datatype=DataType.INT16, values=16)
    simdata3 = SimData(10, datatype=DataType.BITS, values=16)

    def test_simdevice_default_mcb(self):
        """Default is None, meaning the builtin control block."""
        assert SimDevice(1, self.simdata1).mcb is None
        assert SimDevice(1, self.simdata1, mcb=None).mcb is None

    def test_simdevice_custom_mcb(self):
        """Keep the supplied block and the existing positional arguments."""
        identity = ModbusDeviceIdentification()
        control = ModbusControlBlock(identity)
        device = SimDevice(1, self.simdata1, False, self.my_action, mcb=control)
        assert device.mcb
        assert isinstance(device.mcb, ModbusControlBlock)
        assert device.mcb.identity == identity
        assert device.action == self.my_action

    def test_simdevice_invalid_mcb(self):
        """Reject an invalid control block at construction."""
        with pytest.raises(TypeError, match="mcb= must be a ModbusControlBlock"):
            SimDevice(1, self.simdata1, mcb=cast(ModbusControlBlock, False))

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": 0, "simdata": [SimData(2, datatype=DataType.STRING, values="test")]},
            {"id": 0, "simdata": ([simdata3], [simdata3], [simdata1], [simdata3])},
            {"id": 0, "simdata": simdata2},
            {"id": 0, "simdata": [simdata2, simdata1]},
        ],
    )
    def test_simdevice_instanciate(self, kwargs):
        """Test that simdata can be objects."""
        SimDevice(**kwargs)

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"id": 0},
            {"id": 0, "simdata": [simdata1], "identity": 123},
            {"simdata": []},
            {"id": 0, "simdata": (simdata3, [simdata3], [simdata1], [simdata3])},
            {"id": 0, "simdata": ([simdata3], [simdata1], [simdata3])},
            {"id": 0, "simdata": (["not ok"], [simdata3], [simdata1], [simdata3])},
            {"id": 0, "simdata": ([simdata1], [simdata3], [simdata1], [simdata1])},
            {"id": 0, "simdata": ([simdata3], [simdata1], [simdata1], [simdata1])},
            {"id": 0, "simdata": ([simdata3], [simdata3], [simdata1], "not ok")},
            {"id": "not ok", "simdata": [simdata1]},
            {"id": 1.0, "simdata": [simdata1]},
            {"id": 1, "simdata": [simdata1, simdata1]},
            {"id": 256, "simdata": [simdata1]},
            {"id": -1, "simdata": [simdata1]},
            {"id": 1, "simdata": [simdata1], "word_order_big": "hmm"},
            {"id": 1, "simdata": [simdata1], "byte_order_big": "hmm"},
            {"id": 0, "simdata": ["not ok"]},
        ],
    )
    def test_simdevice_not_ok(self, kwargs):
        """Test that simdata can be objects."""
        with pytest.raises(TypeError):
            SimDevice(**kwargs)

    @pytest.mark.parametrize(
        ("block", "expect"),
        [
            ([SimData(0, values=0xFFFF, datatype=DataType.BITS)], 0),
            ([SimData(0, values=[0xFFFF], datatype=DataType.BITS)], 0),
            ([SimData(0, values=[True] * 16, datatype=DataType.BITS)], 0),
            ([SimData(0, values="hello", datatype=DataType.STRING)], 0),
            # (SimData(0), 0),
            ("no valid", 2),
            (["no valid"], 2),
        ],
    )
    def test_simdevice_block(self, block, expect):
        """Test that simdata can be objects."""
        if not expect:
            SimDevice(id=0, simdata=block)
        else:  # expect == 2:
            with pytest.raises(TypeError):
                SimDevice(id=0, simdata=block)

    async def test_simdevice_action(self):
        """Test action."""
        await self.my_action(0, 0, 0, 0, 0, [], None)
        self.my_sync_action(0, 0, 0, 0, 0, [], None)
        SimDevice(1, simdata=[SimData(1)], action=self.my_action)
        SimDevice(
            0,
            simdata=(
                [self.simdata3],
                [self.simdata3],
                [self.simdata1],
                [self.simdata3],
            ),
            action=self.my_action,
        )
        with pytest.raises(TypeError):
            SimDevice(1, simdata=[SimData(1)], action=self.my_sync_action)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            SimDevice(1, simdata=[SimData(1)], action="no good")  # type: ignore[arg-type]

    async def test_simdevice_bit_addressing(self):
        """Test action."""
        sdblock = ([self.simdata3], [self.simdata3], [self.simdata1], [self.simdata3])
        SimDevice(1, simdata=[SimData(1)], use_bit_addressing=False)
        SimDevice(1, simdata=[SimData(1)], use_bit_addressing=True)
        SimDevice(1, simdata=sdblock, use_bit_addressing=True)
        with pytest.raises(TypeError):
            SimDevice(1, simdata=sdblock, use_bit_addressing=False)

    @pytest.mark.parametrize(
        ("block", "result"),
        [
            (
                [
                    SimData(2, values=125, datatype=DataType.REGISTERS),
                    SimData(1, values=123, datatype=DataType.REGISTERS),
                ],
                (
                    1,
                    [123, 125, 0],
                    [DataType.INT16, DataType.INT16, DataType.REGISTERS],
                ),
            ),
            (
                [SimData(1, values=123, readonly=True, datatype=DataType.INT16)],
                (
                    1,
                    [123, 0],
                    [
                        DataType.INT16 | SimUtils.RunTimeFlag_READONLY,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [SimData(1, values="ABC", datatype=DataType.STRING)],
                (1, [0x4142, 0x4300, 0], [DataType.STRING, 0, DataType.REGISTERS]),
            ),
            (
                [
                    SimData(1, values="ABC", datatype=DataType.STRING),
                    SimData(3, values="ABC", datatype=DataType.STRING),
                ],
                (
                    1,
                    [0x4142, 0x4300, 0x4142, 0x4300, 0],
                    [DataType.STRING, 0, DataType.STRING, 0, DataType.REGISTERS],
                ),
            ),
            (
                [SimData(0, values=0xFFFF, datatype=DataType.BITS)],
                (0, [65535, 0], [DataType.BITS, DataType.REGISTERS]),
            ),
            (
                [SimData(0, values=[0xFFFF, 0xFFFF], datatype=DataType.BITS)],
                (0, [65535, 65535, 0], [DataType.BITS, 0, DataType.REGISTERS]),
            ),
            (
                [
                    SimData(
                        0,
                        values=[True] * 2 + [False] * 6 + [False] * 8,
                        datatype=DataType.BITS,
                    )
                ],
                (0, [3, 0], [DataType.BITS, DataType.REGISTERS]),
            ),
            (
                [
                    SimData(
                        0,
                        values=[True] * 2 + [False] * 6 + [True] + [False] * 6 + [True],
                        datatype=DataType.BITS,
                    )
                ],
                (0, [33027, 0], [DataType.BITS, DataType.REGISTERS]),
            ),
            (
                [
                    SimData(1, values=123, datatype=DataType.INT16),
                    SimData(3, values=456, datatype=DataType.INT16),
                ],
                (
                    1,
                    [123, 0, 456, 0],
                    [
                        DataType.INT16,
                        DataType.REGISTERS,
                        DataType.INT16,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(1, values=123, datatype=DataType.REGISTERS),
                    SimData(3, values=456, datatype=DataType.REGISTERS),
                ],
                (
                    1,
                    [123, 0, 456, 0],
                    [
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(1, datatype=DataType.REGISTERS),
                    SimData(3, datatype=DataType.REGISTERS),
                ],
                (
                    1,
                    [0, 0, 0, 0],
                    [
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=123, datatype=DataType.INT32),
                    SimData(3, values=456, datatype=DataType.INT32),
                ],
                (
                    0,
                    [0, 123, 0, 0, 456, 0],
                    [
                        DataType.INT32,
                        0,
                        DataType.REGISTERS,
                        DataType.INT32,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=123, datatype=DataType.INT32),
                    SimData(2, values=456, datatype=DataType.INT32),
                ],
                (
                    0,
                    [0, 123, 0, 456, 0],
                    [DataType.INT32, 0, DataType.INT32, 0, DataType.REGISTERS],
                ),
            ),
            (
                [
                    SimData(0, values=123, datatype=DataType.UINT32),
                    SimData(3, values=456, datatype=DataType.UINT32),
                ],
                (
                    0,
                    [0, 123, 0, 0, 456, 0],
                    [
                        DataType.UINT32,
                        0,
                        DataType.REGISTERS,
                        DataType.UINT32,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=27123.5, datatype=DataType.FLOAT32),
                    SimData(3, values=-3.141592, datatype=DataType.FLOAT32),
                ],
                (
                    0,
                    [0x46D3, 0xE700, 0, 0xC049, 0x0FD8, 0],
                    [
                        DataType.FLOAT32,
                        0,
                        DataType.REGISTERS,
                        DataType.FLOAT32,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=-1234567890123456789, datatype=DataType.INT64),
                    SimData(5, values=1234567890123456789, datatype=DataType.INT64),
                ],
                (
                    0,
                    [
                        0xEEDD,
                        0xEF0B,
                        0x8216,
                        0x7EEB,
                        0,
                        0x1122,
                        0x10F4,
                        0x7DE9,
                        0x8115,
                        0,
                    ],
                    [
                        DataType.INT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                        DataType.INT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=1234567890123456789, datatype=DataType.UINT64),
                    SimData(5, values=1234567890123456789, datatype=DataType.UINT64),
                ],
                (
                    0,
                    [
                        0x1122,
                        0x10F4,
                        0x7DE9,
                        0x8115,
                        0,
                        0x1122,
                        0x10F4,
                        0x7DE9,
                        0x8115,
                        0,
                    ],
                    [
                        DataType.UINT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                        DataType.UINT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
            (
                [
                    SimData(0, values=3.14159265358979, datatype=DataType.FLOAT64),
                    SimData(5, values=-3.14159265358979, datatype=DataType.FLOAT64),
                ],
                (
                    0,
                    [
                        0x4009,
                        0x21FB,
                        0x5444,
                        0x2D11,
                        0,
                        0xC009,
                        0x21FB,
                        0x5444,
                        0x2D11,
                        0,
                    ],
                    [
                        DataType.FLOAT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                        DataType.FLOAT64,
                        0,
                        0,
                        0,
                        DataType.REGISTERS,
                    ],
                ),
            ),
        ],
    )
    def test_simdevice_build(self, block, result):
        """Test build_device() ok."""
        sd = SimDevice(id=1, simdata=block)
        lists = sd.build_device()
        assert cast(tuple, lists)[0] == result[0]
        assert cast(tuple, lists)[1] == result[1]

    def test_simdevice_build_blocks(self):
        """Test build_device() ok."""
        block = (
            [SimData(0, values=123, datatype=DataType.BITS)],
            [SimData(0, values=123, readonly=True, datatype=DataType.BITS)],
            [SimData(0, values=123, datatype=DataType.INT16)],
            [SimData(0, values=123, datatype=DataType.INT16)],
        )
        result = {
            "c": (0, [123, 0], [DataType.BITS, DataType.REGISTERS]),
            "d": (0, [123, 0], [DataType.BITS, DataType.REGISTERS]),
            "h": (0, [123, 0], [DataType.INT16, DataType.REGISTERS]),
            "i": (0, [123, 0], [DataType.INT16, DataType.REGISTERS]),
        }
        sd = SimDevice(id=1, simdata=block)
        lists = sd.build_device()
        assert lists == result

    @pytest.mark.parametrize(
        ("block", "registers", "addr"),
        [
            ([SimData(0, values=123, datatype=DataType.BITS)], [0x007B, 0x0000], 0),
            ([SimData(0, values=True, datatype=DataType.BITS)], [0x0001, 0x0000], 0),
            (
                [SimData(1, values=123, datatype=DataType.BITS)],
                [0x00F6, 0x0000, 0x0000],
                0,
            ),
            (
                [
                    SimData(0, values=[True] + [False] * 7, datatype=DataType.BITS),
                    SimData(9, values=[True], datatype=DataType.BITS),
                ],
                [0x0201, 0x0000],
                0,
            ),
            (
                [
                    SimData(0, values=[True] + [False] * 7, datatype=DataType.BITS),
                    SimData(10, values=[True], datatype=DataType.BITS),
                ],
                [0x0401, 0x0000],
                0,
            ),
            ([SimData(16, values=123, datatype=DataType.BITS)], [0x007B, 0x0000], 1),
            (
                [SimData(15, values=123, datatype=DataType.BITS)],
                [0x8000, 0x003D, 0x0000],
                0,
            ),
        ],
    )
    def test_simdevice_build_bits(self, block, registers, addr):
        """Test build_device() ok."""
        sim123 = [SimData(addr, values=123, datatype=DataType.INT16)]
        sd = SimDevice(id=1, simdata=(block, block, sim123, sim123))
        reg_len = len(registers) - 2
        result = {
            "c": (
                addr,
                registers,
                [DataType.BITS] + [0] * reg_len + [DataType.REGISTERS],
            ),
            "d": (
                addr,
                registers,
                [DataType.BITS] + [0] * reg_len + [DataType.REGISTERS],
            ),
            "h": (addr, [123, 0], [DataType.INT16, DataType.REGISTERS]),
            "i": (addr, [123, 0], [DataType.INT16, DataType.REGISTERS]),
        }
        lists = cast(dict[str, SimRegs], sd.build_device())
        assert lists == result

    @pytest.mark.parametrize("count", range(1, 4))
    @pytest.mark.parametrize("data_count", range(1, 4))
    def test_simdevice_build_count(self, count, data_count):
        """Test build_device() ok."""
        list_data = []
        start_addr = 1
        regs = [123]
        flags = [DataType.REGISTERS]
        for _ in range(data_count):
            list_data.append(
                SimData(
                    start_addr, count=count, values=123, datatype=DataType.REGISTERS
                )
            )
            start_addr += count
        sd = SimDevice(id=1, simdata=list_data)
        lists = sd.build_device()
        result = (
            1,
            regs * count * data_count + [0],
            flags * count * data_count + [DataType.REGISTERS],
        )
        assert lists == result

    @pytest.mark.parametrize(
        ("datatype", "values"),
        [
            (DataType.UINT32, 0x12345678),
            (DataType.UINT16, [41, 42]),
            (DataType.STRING, "abc"),
        ],
    )
    def test_simdevice_last_register(self, datatype, values):
        """Two registers fit at 65534 but not at 65535."""
        SimDevice(1, SimData(65534, datatype=datatype, values=values))
        with pytest.raises(TypeError, match="outside address range"):
            SimDevice(1, SimData(65535, datatype=datatype, values=values))

    def test_simdevice_last_bits(self):
        """Sixteen shared bits occupy one register, but sixteen coils."""
        bits = SimData(65535, count=16, values=True, datatype=DataType.BITS)
        shared = SimDevice(1, bits)
        assert cast(SimRegs, shared.build_device())[1][0] == 0xFFFF
        with pytest.raises(TypeError, match="outside address range"):
            SimDevice(1, ([bits], [], [], []))

    def test_simdevice_adjacent_bits_block(self):
        """Test adjacent bit entries do not overlap."""
        regs = [SimData(0, values=[0] * 4, datatype=DataType.REGISTERS)]
        bits = [
            SimData(0, count=4, values=True, datatype=DataType.BITS),
            SimData(4, count=4, values=True, datatype=DataType.BITS),
        ]
        sd = SimDevice(id=1, simdata=(bits, bits, regs, regs))
        assert cast(dict[str, SimRegs], sd.build_device())["c"][1][0] == 0xFF

    @pytest.mark.parametrize(
        "block",
        [
            [
                SimData(0, count=4, values=1, datatype=DataType.REGISTERS),
                SimData(100, count=10, values=2, datatype=DataType.REGISTERS),
                SimData(105, count=10, values=3, datatype=DataType.REGISTERS),
            ],
            [
                SimData(0, count=2, values="ABCD", datatype=DataType.STRING),
                SimData(3, values=1, datatype=DataType.REGISTERS),
            ],
        ],
    )
    def test_simdevice_overlap(self, block):
        """Test real overlaps are detected."""
        with pytest.raises(TypeError, match="overlapping"):
            SimDevice(id=1, simdata=block)

    def test_simdevice_adjacent_string(self):
        """Test string followed by register does not overlap."""
        SimDevice(
            id=1,
            simdata=[
                SimData(0, count=2, values="ABCD", datatype=DataType.STRING),
                SimData(4, values=1, datatype=DataType.REGISTERS),
            ],
        )

    @pytest.mark.parametrize(
        ("block", "result"),
        [
            ([], (0, [0], [DataType.REGISTERS])),
            (
                ([], [], [], []),
                {
                    "c": (0, [0], [DataType.REGISTERS]),
                    "d": (0, [0], [DataType.REGISTERS]),
                    "h": (0, [0], [DataType.REGISTERS]),
                    "i": (0, [0], [DataType.REGISTERS]),
                },
            ),
            (
                ([], [], [SimData(0, values=7, datatype=DataType.REGISTERS)], []),
                {
                    "c": (0, [0], [DataType.REGISTERS]),
                    "d": (0, [0], [DataType.REGISTERS]),
                    "h": (0, [7, 0], [DataType.REGISTERS, DataType.REGISTERS]),
                    "i": (0, [0], [DataType.REGISTERS]),
                },
            ),
        ],
    )
    def test_simdevice_empty_block(self, block, result):
        """Test empty blocks build to a single invalid entry."""
        sd = SimDevice(id=1, simdata=block)
        assert sd.build_device() == result

    @pytest.mark.parametrize("reg_count", [1, 2])
    def test_simdevice_shared_bits_count(self, reg_count):
        """Test bits defined with count= in a shared block."""
        sd = SimDevice(
            id=1,
            simdata=[
                SimData(100, count=16 * reg_count, values=True, datatype=DataType.BITS),
                SimData(100 + reg_count, values=7, datatype=DataType.REGISTERS),
            ],
        )
        assert sd.build_device() == (
            100,
            [0xFFFF] * reg_count + [7, 0],
            [DataType.BITS] * reg_count + [DataType.REGISTERS, DataType.REGISTERS],
        )


class TestSimDataInDevice:
    """Test SimData builder methods."""

    @pytest.mark.parametrize(
        ("value", "value_type"),
        [
            (-32768, DataType.INT16),
            (65535, DataType.UINT16),
            (2**63 - 1, DataType.INT64),
            (2**64 - 1, DataType.UINT64),
            (65535, DataType.BITS),
            (3.4028234663852886e38, DataType.FLOAT32),
            (1e300, DataType.FLOAT64),
            (float("inf"), DataType.FLOAT32),
        ],
    )
    def test_simdata_value_range_limit(self, value, value_type):
        """Test simdata value at the limit of the datatype."""
        simdata = SimData(0, values=value, datatype=value_type)
        SimDevice.simdata_build_registers(simdata, False)

    @pytest.mark.parametrize(("values"), [1, [1, 2]])
    def test_simdata_value_invalid(self, values):
        """Test invalid."""
        with pytest.raises(TypeError):
            SimData(0, values=values, datatype=DataType.REGISTERS)

    @pytest.mark.parametrize(
        ("value", "value_type", "regs"),
        [
            (27123, DataType.INT16, [27123]),
            (-27123, DataType.INT16, [0x960D]),
            ([-27123, 27123], DataType.INT16, [0x960D, 0x69F3]),
            ([32145678, -32145678], DataType.INT32, [0x01EA, 0x810E, 0xFE15, 0x7EF2]),
            (27123, DataType.REGISTERS, [0x69F3]),
            (-27124, DataType.INT16, [0x960C]),
            (27123, DataType.UINT16, [0x69F3]),
            (-32145678, DataType.INT32, [0xFE15, 0x7EF2]),
            (32145678, DataType.UINT32, [0x01EA, 0x810E]),
            (-1234567890123456789, DataType.INT64, [0xEEDD, 0xEF0B, 0x8216, 0x7EEB]),
            (1234567890123456789, DataType.UINT64, [0x1122, 0x10F4, 0x7DE9, 0x8115]),
            (27123.5, DataType.FLOAT32, [0x46D3, 0xE700]),
            (3.141592, DataType.FLOAT32, [0x4049, 0x0FD8]),
            (-3.141592, DataType.FLOAT32, [0xC049, 0x0FD8]),
            (27123.5, DataType.FLOAT64, [0x40DA, 0x7CE0, 0x0000, 0x0000]),
            (3.14159265358979, DataType.FLOAT64, [0x4009, 0x21FB, 0x5444, 0x2D11]),
            (-3.14159265358979, DataType.FLOAT64, [0xC009, 0x21FB, 0x5444, 0x2D11]),
            (0x0100, DataType.BITS, [256]),
            (123, DataType.BITS, [123]),
            ([123], DataType.BITS, [123]),
            ([0x0100, 0x0001], DataType.BITS, [256, 1]),
            ([True] + [False] * 15, DataType.BITS, [1]),
            ([True] + [False] * 8 + [True] + [False] * 6, DataType.BITS, [513]),
            (
                [True] + [False] * 15 + [False] * 8 + [True] + [False] * 7,
                DataType.BITS,
                [1, 256],
            ),
        ],
    )
    def test_simdata_build_registers(self, value, value_type, regs):
        """Test simdata value."""
        sd = SimData(0, values=value, datatype=value_type)
        build_regs = SimDevice.simdata_build_registers(sd, False)
        assert build_regs == regs

    @pytest.mark.parametrize(
        ("value", "code", "expect"),
        [
            ("ABC", "utf-8", [0x4142, 0x4300]),
            ("abcdÇ", "utf-8", [0x6162, 0x6364, 0xC387]),
            ("abcdÇ", "cp437", [0x6162, 0x6364, 0x8000]),
            (["ABC", "DEFG"], "utf-8", [0x4142, 0x4300, 0x4445, 0x4647]),
        ],
    )
    def test_simdata_build_string(self, value, code, expect):
        """Test simdata value."""
        sd = SimData(0, values=value, datatype=DataType.STRING, string_encoding=code)
        build_regs = SimDevice.simdata_build_registers(sd, False)
        assert build_regs == expect

    @pytest.mark.parametrize(
        ("value", "regs"),
        [
            ([True, False, True], [True, False, True]),
            (
                [True] + [False] * 14 + [True, False],
                [True] + [False] * 14 + [True, False],
            ),
            (0x0001, [True] + [False] * 15),
            (0x0100, [False] * 8 + [True] + [False] * 7),
            ([256, 1], [False] * 8 + [True] + [False] * 7 + [True] + [False] * 15),
        ],
    )
    def test_simdata_build_bit_block(self, value, regs):
        """Test simdata value."""
        sd = SimData(11, values=value, datatype=DataType.BITS)
        build_regs = SimDevice.simdata_build_registers(sd, True)
        assert build_regs == regs

    @pytest.mark.parametrize("readonly", [False, True])
    @pytest.mark.parametrize(
        ("datatype", "value"),
        [(DataType.INT16, 1), (DataType.FLOAT32, 1.5), (DataType.STRING, "A")],
    )
    def test_simdata_build_flags(self, datatype, value, readonly):
        """Test simdata runtime flags."""
        sd = SimData(0, values=value, datatype=datatype, readonly=readonly)
        flags = SimDevice.simdata_build_flags(sd)
        assert flags & SimUtils.RunTimeFlag_TYPE == datatype
        assert bool(flags & SimUtils.RunTimeFlag_READONLY) == readonly

    def test_simdata_build_updated_simdata(self):
        """Test simdata value."""
        sd = SimData(0, values="ABC", datatype=DataType.STRING)
        build_regs = SimDevice.simdata_build_registers(sd, False)
        assert build_regs == [0x4142, 0x4300]
        sd.values = "ABCDEF"
        build_regs = SimDevice.simdata_build_registers(sd, False)
        assert build_regs == [0x4142, 0x4344, 0x4546]

        sd.values = 123
        with pytest.raises(TypeError):
            SimDevice.simdata_build_registers(sd, False)
        sd = SimData(0, values=[True, True], datatype=DataType.BITS)
        with pytest.raises(TypeError):
            SimDevice.simdata_build_registers(sd, False)

    @pytest.mark.parametrize("count", range(1, 4))
    @pytest.mark.parametrize(
        ("value", "datatype", "regs"),
        [
            ("ABCD", DataType.STRING, [0x4142, 0x4344]),
            (["AB", "CD"], DataType.STRING, [0x4142, 0x4344]),
            ([True] * 16, DataType.BITS, [0xFFFF]),
            (7, DataType.INT16, [7]),
            (7, DataType.INT32, [0, 7]),
            ([3, 2], DataType.REGISTERS, [3, 2]),
        ],
    )
    def test_simdata_build_count(self, count, value, datatype, regs):
        """Test build_registers() returns all registers, count= included."""
        sd = SimData(0, count=count, values=value, datatype=datatype)
        assert SimDevice.simdata_build_registers(sd, False) == regs * count

    @pytest.mark.parametrize("count", range(1, 4))
    def test_simdata_build_count_bit_block(self, count):
        """Test build_registers() with block bits and count=."""
        sd = SimData(0, count=count, values=[True, False], datatype=DataType.BITS)
        assert SimDevice.simdata_build_registers(sd, True) == [True, False] * count

    @pytest.mark.parametrize(
        ("count", "value", "regs"),
        [
            (16, True, [0xFFFF]),
            (16, False, [0]),
            (32, True, [0xFFFF, 0xFFFF]),
            (8, [True, False], [0x5555]),
            (2, [True] + [False] * 7, [0x0101]),
            (2, [True] + [False] * 23, [0x0001, 0x0100, 0x0000]),
        ],
    )
    def test_simdata_build_count_bit_shared(self, count, value, regs):
        """Test build_registers() with shared bits and count=."""
        sd = SimData(0, count=count, values=value, datatype=DataType.BITS)
        assert SimDevice.simdata_build_registers(sd, False) == regs

    @pytest.mark.parametrize("count", [1, 15, 17])
    def test_simdata_build_count_bit_shared_illegal(self, count):
        """Test build_registers() with shared bits, not filling the registers."""
        sd = SimData(0, count=count, values=True, datatype=DataType.BITS)
        with pytest.raises(TypeError, match="multiple of 16"):
            SimDevice.simdata_build_registers(sd, False)
