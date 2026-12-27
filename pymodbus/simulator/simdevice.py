"""Simulator device model classes."""

from __future__ import annotations

import inspect
import struct
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import TypeAlias, cast

from ..constants import ExcCodes
from ..pdu.device import ModbusControlBlock
from .simdata import SimData
from .simutils import DataType, SimUtils


SimAction: TypeAlias = Callable[
    [int, int, int, int, int, list[int], list[int] | list[bool] | None],
    Coroutine[None, None, ExcCodes | None],
]
SimRegs: TypeAlias = tuple[int, list[int], list[int]]
TUPLE_NAMES = ("coils", "discrete inputs", "holding registers", "input registers")


@dataclass
class SimDevice:
    """Configure a device with parameters and registers.

    Registers are defined as a list of SimData objects (block).

    Some old devices uses 4 distinct blocks instead of a shared block, to
    support these devices, define the 4 blocks and add them as a set.

    When using distinct blocks, coils and discrete inputs are addressed differently,
    each register represent 1 coil/relay

    **Device with shared registers**::

        SimDevice(
            id=1,
            simdata=[SimData(...)]
        )

    **Device with non-shared registers**::

        SimDevice(
            id=1,
            simdata=([SimData(...)], [SimData(...)], [SimData(...)], [SimData(...)]),
        )

    A server can be configured with either a single :class:`SimDevice` or a list of :class:`SimDevice`
    to simulate a RS485 line.
    """

    #: Address/id of device
    #:
    #: id=0 responds to all devices, except those specifically defined.
    #: a request is responded to as follows:
    #: if id=0 is defined:
    #:
    #:   request.dev_id dev_id > 0 and not defined is converted to request.dev_id=0
    #:   request.dev_id == 0 is responded to with dev_id 0
    #:   in other words the server responds nicely to all requests independent of dev_id, but do not handle broadcast.
    #:
    #: if id=0 is NOT defined:
    #:
    #:   request.dev_id > 0 and not defined is ignored with a log entry
    #:   request.dev_id == 0 is responded to with all defined dev_id
    #:   in other words the server only responds to defined dev_id, but do handle broadcast.
    #:   REMARK: is the server parameter ignore_missing_devices == False, the server will abort
    id: int

    #: List of register blocks (shared registers)
    #: or a tuple with 4 lists of register blocks (non-shared registers)
    #:
    #: The tuple is defined as:
    #:   (<coils>, <discrete inputs>, <holding registers>, <input registers>)
    #:
    #: ..tip:: addresses not defined are invalid and will produce an ExceptionResponse
    simdata: (
        SimData
        | list[SimData]
        | tuple[list[SimData], list[SimData], list[SimData], list[SimData]]
    )

    #: Define coil/discrete input addressing in shared mode.
    #:
    #: False, means the register is addressed, and single bits cannot be addressed.
    #: True, means single bit is being addressed.
    #: effictive address is register_address * 16 + bit_offset.
    #:
    #: Example:
    #:    SimData(200, values=[True] + [False] * 15, datatype=DataType.BITS)
    #: with use_bit_addressing=False:
    #:    read_coils(200) returns [True] + [False] * 7
    #:    read_coils(200, count=16) returns [True] + [False] * 15
    #: with use_bit_addressing=True:
    #:    read_coils(200*16) returns [True] + [False] * 7
    #:    read_coils(200*16, count=16) returns [True] + [False] * 15
    use_bit_addressing: bool | None = None

    #: Define what to do with non defined adresses between SimData
    #: 
    #: False, means a TypeError is raised, when a missing address is detected
    #: True, means missing addresses are padded as invalid
    pad_not_defined_address: bool = False
    
    #: Function to call when registers are being accessed.
    #:
    #: **Example function:**
    #:
    #: .. code-block:: python
    #:
    #:     async def my_action(
    #:         function_code: int,    # request function code
    #:         start_address: int,    # address of current_registers[0]
    #:         address: int,          # request address
    #:         count: int,            # request count, see below
    #:         reg_count: int,        # number of registers accessed, see below
    #:         current_registers: list[int],  # current registers (modify inline)
    #:         set_values: list[int] | list[bool] | None  # request values to be written (None for read requests)
    #:     ) -> ExcCodes | None:
    #:
    #: count is the count from the request:
    #:
    #: - coils / discrete inputs: number of bits
    #:
    #: - holding / input registers: number of registers
    #:
    #: reg_count is always the number of 16 bit registers the request accesses.
    #: It is equal to count for holding / input registers.
    #:
    #: Example: read_coils(0, count=20) calls action with count=20 and reg_count=2.
    #:
    #: action can:
    #:
    #: - update registers (affect the current and future responses)
    #:
    #: - update set_values (affect the register update)
    #:
    #: - return a member of :class:`ExcCodes`.
    #:
    #: .. tip:: use functools.partial to add extra parameters if needed.
    action: SimAction | None = None

    #: Device control block, None uses the builtin control block.
    mcb: ModbusControlBlock | None = None

    def __check_simple(self) -> None:
        """Check simple parameters."""
        if not isinstance(self.id, int) or not 0 <= self.id <= 255:
            raise TypeError("0 <= id < 255")
        if self.mcb is not None and not isinstance(self.mcb, ModbusControlBlock):
            raise TypeError("mcb= must be a ModbusControlBlock")
        if self.action and not (
            callable(self.action) and inspect.iscoroutinefunction(self.action)
        ):
            raise TypeError("action= must be a async function")

    def __check_simple2(self) -> None:
        """Check simple parameters."""
        if isinstance(self.simdata, tuple):
            if self.use_bit_addressing is None:
                self.use_bit_addressing = True
            self.__check_simple_blocks()
            if not self.use_bit_addressing:
                raise TypeError(
                    "use_bit_addressing=False is only supported with shared blocks"
                )
        else:
            if self.use_bit_addressing is None:
                self.use_bit_addressing = False
            x_simdata = (
                self.simdata if isinstance(self.simdata, list) else [self.simdata]
            )
            for inx, entry in enumerate(x_simdata):
                if not isinstance(entry, SimData):
                    raise TypeError(f"simdata=list[{inx}] is not a SimData entry")

    def __check_simple_blocks(self) -> None:
        """Check simple parameters."""
        if not (isinstance(self.simdata, tuple) and len(self.simdata) == 4):
            raise TypeError(
                "simdata= must be SimData, list of SimData or tuple with 4 list of SimData"
            )
        for i in range(4):
            sim_list = self.simdata[i]
            if not isinstance(sim_list, list):
                raise TypeError(f"simdata=tuple[{TUPLE_NAMES[i]}] -> must be a list")
            for inx, entry in enumerate(sim_list):
                if not isinstance(entry, SimData):
                    raise TypeError(
                        f"simdata[{inx}]=tuple[{TUPLE_NAMES[i]}] -> list[{inx}] is not a SimData entry"
                    )
                if i < 2 and entry.datatype != DataType.BITS:
                    raise TypeError(
                        f"simdata[{inx}]=tuple[{TUPLE_NAMES[i]}] -> list[{inx}] not DataType.BITS, not allowed"
                    )

    def __check_block(self, block: list[SimData], use_bits: bool, name: str) -> None:
        """Check block content."""
        if not block:
            return
        x_block = sorted(block, key=lambda x: x.address)
        last_address = x_block[0].address - 1
        for entry in x_block:
            last_address = self.__check_block_entries(
                last_address, entry, use_bits, name
            )

    def __check_block_entries(
        self, last_address: int, entry: SimData, use_bits: bool, _name: str
    ) -> int:
        """Check block entries."""
        if entry.address <= last_address:
            raise TypeError(f"SimData address {entry.address} is overlapping!")
        if (
            end_address := entry.address
            + len(self.simdata_build_registers(entry, use_bits))
            - 1
        ) > 65535:
            raise TypeError(f"SimData end address {end_address} outside address range")
        return end_address

    def __check_parameters(self) -> None:
        """Check all parameters."""
        self.__check_simple()
        self.__check_simple2()
        if isinstance(self.simdata, tuple):
            for i in range(4):
                self.__check_block(self.simdata[i], (i in {0, 1}), TUPLE_NAMES[i])
        else:
            x_simdata = (
                self.simdata if isinstance(self.simdata, list) else [self.simdata]
            )
            self.__check_block(x_simdata, False, "list")

    def __post_init__(self) -> None:
        """Define a device."""
        self.__check_parameters()

    def __create_simdata(
        self,
        simdata: SimData,
        flag_list: list[int],
        reg_list: list[int],
        use_bits: bool,
    ) -> None:
        """Build registers for single SimData."""
        flag_normal = self.simdata_build_flags(simdata)
        blocks_regs = self.simdata_build_registers(simdata, use_bits)
        # BITS can have less than 1 register for each count
        one_count = max(1, len(blocks_regs) // simdata.count)
        for inx, register in enumerate(blocks_regs):
            if inx % one_count:
                flag_list.append(flag_normal & ~SimUtils.RunTimeFlag_TYPE)
            else:
                flag_list.append(flag_normal)
            reg_list.append(register)

    def __create_block(self, simdata: list[SimData]) -> SimRegs:
        """Create registers for device."""
        if not simdata:
            return (0, [0], [DataType.REGISTERS])
        flag_list: list[int] = []
        reg_list: list[int] = []
        start_address = simdata[0].address
        for entry in simdata:
            next_address = start_address + len(reg_list)
            while next_address < entry.address:
                flag_list.append(DataType.REGISTERS)
                reg_list.append(0)
                next_address += 1
            self.__create_simdata(entry, flag_list, reg_list, False)
        flag_list.append(DataType.REGISTERS)
        reg_list.append(0)
        return (start_address, reg_list, flag_list)

    def __create_block_bits(self, simdata: list[SimData]) -> SimRegs:
        """Create registers for device."""
        if not simdata:
            return (0, [0], [DataType.REGISTERS])
        bit_list: list[bool] = []
        start_address = simdata[0].address
        if offset := start_address % 16:
            bit_list.extend([False] * offset)
            start_address -= offset
        for entry in simdata:
            if (next_address := start_address + len(bit_list)) < entry.address:
                bit_list.extend([False] * (entry.address - next_address))
                next_address = start_address + len(bit_list)
            entry_bits = self.simdata_build_registers(entry, True)
            bit_list.extend(cast(list[bool], entry_bits))
        if remains := len(bit_list) % 16:
            bit_list.extend([False] * (16 - remains))

        flag_list: list[int] = (
            [DataType.BITS] + [0] * (int(len(bit_list) / 16) - 1) + [DataType.REGISTERS]
        )
        bit_list.extend([False] * (len(bit_list) % 16))
        reg_list = SimUtils.bitsToRegisters(bit_list)
        reg_list.append(0)
        return (int(start_address / 16), reg_list, flag_list)

    def build_undefined_bits(self) -> dict[str, list[int]]:
        """Build registers with the undefined coils / discrete inputs set (non-shared blocks)."""
        masks: dict[str, list[int]] = {}
        if not isinstance(self.simdata, tuple):
            return masks
        for block_id, simdata in zip(("c", "d"), self.simdata):
            if not simdata:
                continue
            defined = {
                entry.address + inx
                for entry in simdata
                for inx in range(len(self.simdata_build_registers(entry, True)))
            }
            start = min(defined) // 16 * 16
            end = (max(defined) // 16 + 1) * 16
            masks[block_id] = SimUtils.bitsToRegisters(
                [address not in defined for address in range(start, end)]
            )
        return masks

    def build_device(self) -> SimRegs | dict[str, SimRegs]:
        """Check simdata and built runtime structure."""
        self.__check_parameters()
        if not isinstance(self.simdata, tuple):
            x_simdata = (
                self.simdata if isinstance(self.simdata, list) else [self.simdata]
            )
            x_simdata.sort(key=lambda x: x.address)
            return self.__create_block(x_simdata)
        b: dict[str, SimRegs] = {}
        #  (<coils>, <discrete inputs>, <holding registers>, <input registers>)
        convert = {0: "c", 1: "d", 2: "h", 3: "i"}
        for i in range(4):
            x_simdata = self.simdata[i]
            x_simdata.sort(key=lambda x: x.address)
            if i in {0, 1}:
                b[convert[i]] = self.__create_block_bits(x_simdata)
            else:
                b[convert[i]] = self.__create_block(x_simdata)
        return b

    @staticmethod
    def simdata_build_registers_bits_block(sd: SimData) -> list[bool]:
        """Convert values= to registers from bits (1 bit in each register)."""
        x_values = sd.values if isinstance(sd.values, list) else [sd.values]
        if isinstance(x_values[0], bool):
            return cast(list[bool], x_values)
        return SimUtils.registersToBits(cast(list[int], x_values))

    @staticmethod
    def simdata_build_registers_bits_shared(sd: SimData) -> list[int]:
        """Convert values= to registers from bits (16 bits in each register)."""
        x_values = (
            sd.values if isinstance(sd.values, list) else [sd.values]
        ) * sd.count
        if not isinstance(x_values[0], bool):
            return cast(list[int], x_values)
        if len(x_values) % 16:
            raise TypeError(
                f"SimData address={sd.address} values= * count= must be a multiple of 16"
            )
        return SimUtils.bitsToRegisters(cast(list[bool], x_values))

    @staticmethod
    def simdata_build_registers_string(sd: SimData) -> list[int]:
        """Convert values= to registers from string(s)."""
        x_values = sd.values if isinstance(sd.values, list) else [sd.values]
        blocks_regs: list[int] = []
        for value in x_values:
            bytes_string = cast(str, value).encode(sd.string_encoding)
            regs = SimUtils.bytesToRegisters(bytes_string)
            blocks_regs.extend(regs)
        return blocks_regs

    @staticmethod
    def simdata_build_flags(sd: SimData) -> int:
        """Create the runtime flags (datatype, readonly) of the registers."""
        flags: int = sd.datatype
        if sd.readonly:
            flags |= SimUtils.RunTimeFlag_READONLY
        return flags

    @staticmethod
    def simdata_build_registers(
        sd: SimData, block_bits: bool
    ) -> list[int] | list[bool]:
        """Convert values= to registers."""
        if sd.datatype == DataType.STRING:
            return SimDevice.simdata_build_registers_string(sd) * sd.count
        if block_bits:
            return SimDevice.simdata_build_registers_bits_block(sd) * sd.count
        if sd.datatype == DataType.BITS:
            return SimDevice.simdata_build_registers_bits_shared(sd)

        x_values = sd.values if isinstance(sd.values, list) else [sd.values]
        _x_datatype, x_struct, _x_len = SimUtils.DATATYPE_STRUCT[sd.datatype]
        blocks_regs: list[int] = []
        for v in x_values:
            byte_list = struct.pack(f">{x_struct}", v)
            blocks_regs.extend(SimUtils.bytesToRegisters(byte_list))
        return blocks_regs * sd.count

    @staticmethod
    def simdata_build_non_shared_bits()
