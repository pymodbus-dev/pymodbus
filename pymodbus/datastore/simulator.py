"""Pymodbus ModbusSimulatorContext."""

from __future__ import annotations

import dataclasses
import enum
import random
import struct
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, NamedTuple

from ..constants import ExcCodes
from ..logging import Log
from ..pdu import ModbusControlBlock


WORD_SIZE = 16


class CellType(enum.IntEnum):
    """Define single cell types."""

    INVALID = enum.auto()
    BITS = enum.auto()
    INT16 = enum.auto()
    UINT16 = enum.auto()
    INT32 = enum.auto()
    UINT32 = enum.auto()
    INT64 = enum.auto()
    UINT64 = enum.auto()
    FLOAT32 = enum.auto()
    FLOAT64 = enum.auto()
    STRING = enum.auto()
    NEXT = enum.auto()

    @classmethod
    def register_count(cls, celltype: CellType) -> int:
        """Return register length (a register is a world, 2 bytes value) for the given cell type."""
        if celltype in [cls.STRING, cls.INVALID, cls.NEXT]:
            raise RuntimeError(
                f"Invalid call to register_count with type {CellType(celltype).name} ({celltype})."
            )

        if celltype in [cls.BITS, cls.INT16, cls.UINT16]:
            return 1
        if cls.is_64(celltype):
            return 4
        return 2

    @classmethod
    def is_int(cls, celltype: CellType) -> bool:
        """Return True if the given cell type represents integer value."""
        return celltype in [
            cls.BITS,
            cls.INT16,
            cls.UINT16,
            cls.INT32,
            cls.UINT32,
            cls.INT64,
            cls.UINT64,
        ]

    @classmethod
    def is_64(cls, celltype: CellType) -> bool:
        """Return True if the given cell type represents 64=bit (8 bytes, 4 registers) value."""
        return celltype in [cls.INT64, cls.UINT64, cls.FLOAT64]


class NumberType(NamedTuple):
    """Describe how a cell type that contains a number is stored."""

    struct_format: str
    maximum_registers: int

    @property
    def maximum(self) -> int | float:
        """Return the largest number, converted from the content of the registers."""
        size = struct.calcsize(self.struct_format)
        value: int | float = struct.unpack(
            self.struct_format, self.maximum_registers.to_bytes(size, "big")
        )[0]
        return value


NUMBER_TYPES: dict[CellType, NumberType] = {
    CellType.BITS: NumberType(">H", 0xFFFF),
    CellType.INT16: NumberType(">h", 0x7FFF),
    CellType.UINT16: NumberType(">H", 0xFFFF),
    CellType.INT32: NumberType(">i", 0x7FFFFFFF),
    CellType.UINT32: NumberType(">I", 0xFFFFFFFF),
    CellType.INT64: NumberType(">q", 0x7FFFFFFFFFFFFFFF),
    CellType.UINT64: NumberType(">Q", 0xFFFFFFFFFFFFFFFF),
    CellType.FLOAT32: NumberType(">f", 0x7F7FFFFF),
    CellType.FLOAT64: NumberType(">d", 0x7FEFFFFFFFFFFFFF),
}


@dataclasses.dataclass(repr=False, eq=False)
class Cell:
    """Handle a single cell."""

    type: CellType = CellType.INVALID
    access: bool = False
    value: int = 0
    action: int = 0
    action_parameters: dict[str, Any] | None = None
    count_read: int = 0
    count_write: int = 0


class TextCell:  # pylint: disable=too-few-public-methods
    """A textual representation of a single cell."""

    type: str
    access: str
    value: str
    action: str
    action_parameters: str
    count_read: str
    count_write: str


@dataclasses.dataclass
class Label:  # pylint: disable=too-many-instance-attributes
    """Defines all dict values.

    :meta private:
    """

    action: str = "action"
    addr: str = "addr"
    any: str = "any"
    co_size: str = "co size"
    defaults: str = "defaults"
    di_size: str = "di size"
    hr_size: str = "hr size"
    increment: str = "increment"
    invalid: str = "invalid"
    ir_size: str = "ir size"
    parameters: str = "parameters"
    method: str = "method"
    next: str = "next"
    none: str = "none"
    random: str = "random"
    repeat: str = "repeat"
    reset: str = "reset"
    setup: str = "setup"
    shared_blocks: str = "shared blocks"
    timestamp: str = "timestamp"
    repeat_to: str = "to"
    type: str = "type"
    type_bits = "bits"
    type_exception: str = "type exception"
    type_int16: str = "int16"
    type_uint16: str = "uint16"
    type_int32: str = "int32"
    type_uint32: str = "uint32"
    type_int64: str = "int64"
    type_uint64: str = "uint64"
    type_float32: str = "float32"
    type_float64: str = "float64"
    type_string: str = "string"
    uptime: str = "uptime"
    value: str = "value"
    write: str = "write"

    @classmethod
    def try_get(cls, key: str, config_part: dict[str, Any]) -> Any:
        """Check if entry is present in config."""
        if key not in config_part:
            raise RuntimeError(
                f"ERROR Configuration invalid, missing {key} in {config_part}"
            )
        return config_part[key]

    @classmethod
    def try_get_default(
        cls,
        key: str,
        config_part: dict[str, Any],
        default_value: Any,
    ) -> Any:
        """Check if entry is present in config."""
        if key not in config_part:
            return default_value
        return config_part[key]


class Setup:
    """Setup simulator.

    :meta private:
    """

    def __init__(self, runtime: Any) -> None:
        """Initialize."""
        super().__init__()
        self.runtime = runtime
        self.config: Any = {}
        self.config_types: dict[str, dict[str, Any]] = {
            Label.type_bits: {
                Label.type: CellType.BITS,
                Label.next: None,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_int16: {
                Label.type: CellType.INT16,
                Label.next: None,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_uint16: {
                Label.type: CellType.UINT16,
                Label.next: None,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_int32: {
                Label.type: CellType.INT32,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_uint32: {
                Label.type: CellType.UINT32,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_int64: {
                Label.type: CellType.INT64,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_uint64: {
                Label.type: CellType.UINT64,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_float32: {
                Label.type: CellType.FLOAT32,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_float64: {
                Label.type: CellType.FLOAT64,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
            Label.type_string: {
                Label.type: CellType.STRING,
                Label.next: CellType.NEXT,
                Label.value: 0,
                Label.action: None,
            },
        }

    def handle_type(
        self,
        celltype: CellType,
        start: int,
        stop: int,
        value: int | float | str,
        action: int,
        action_parameters: dict[str, Any] | None,
    ) -> None:
        """Handle type int16."""
        if celltype == CellType.STRING:
            self.handle_type_string(start, stop, value, action, action_parameters)
            return

        reg_count = CellType.register_count(celltype)
        regs_value = ModbusSimulatorContext.build_registers_from_value(value, celltype)
        for i in range(start, stop, reg_count):
            regs = self.runtime.registers[i : i + reg_count]

            for value_index, reg in enumerate(regs):
                if reg.type != CellType.INVALID:
                    raise RuntimeError(
                        f'ERROR "{CellType(celltype).name}" {i + value_index} used'
                    )

                reg.value = regs_value[value_index]
                if not value_index:
                    reg.type = celltype
                    reg.action = action
                    reg.action_parameters = action_parameters
                else:
                    reg.type = CellType.NEXT

    def handle_type_string(
        self,
        start: int,
        stop: int,
        value: Any,
        action: int,
        action_parameters: dict[str, Any] | None,
    ) -> None:
        """Handle type string."""
        regs = stop - start
        reg_len = regs * 2
        value_bytes = value.encode()
        if len(value_bytes) > reg_len:
            raise RuntimeError(
                f'ERROR "{Label.type_string}" {start} too long "{value}"'
            )
        value_bytes = value_bytes.ljust(reg_len)
        for i in range(stop - start):
            reg = self.runtime.registers[start + i]
            if reg.type != CellType.INVALID:
                raise RuntimeError(f'ERROR "{Label.type_string}" {start + i} used')
            j = i * 2
            reg.value = int.from_bytes(value_bytes[j : j + 2], "big")
            reg.type = CellType.NEXT
        self.runtime.registers[start].type = CellType.STRING
        self.runtime.registers[start].action = action
        self.runtime.registers[start].action_parameters = action_parameters

    def handle_setup_section(self) -> None:
        """Load setup section."""
        layout = Label.try_get(Label.setup, self.config)
        self.runtime.fc_offset = dict.fromkeys(range(25), 0)
        size_co = Label.try_get(Label.co_size, layout)
        size_di = Label.try_get(Label.di_size, layout)
        size_hr = Label.try_get(Label.hr_size, layout)
        size_ir = Label.try_get(Label.ir_size, layout)
        if Label.try_get(Label.shared_blocks, layout):
            total_size = max(size_co, size_di, size_hr, size_ir)
        else:
            # set offset (block) for each function code
            # starting with fc = 1, 5, 15
            self.runtime.fc_offset[2] = size_co
            total_size = size_co + size_di
            self.runtime.fc_offset[4] = total_size
            total_size += size_ir
            for i in (3, 6, 16, 22, 23):
                self.runtime.fc_offset[i] = total_size
            total_size += size_hr
        first_cell = Cell()
        self.runtime.registers = [
            dataclasses.replace(first_cell) for i in range(total_size)
        ]
        self.runtime.register_count = total_size
        self.runtime.type_exception = bool(Label.try_get(Label.type_exception, layout))
        defaults = Label.try_get(Label.defaults, layout)
        defaults_value = Label.try_get(Label.value, defaults)
        defaults_action = Label.try_get(Label.action, defaults)
        for key, entry in self.config_types.items():
            entry[Label.value] = Label.try_get_default(key, defaults_value, None)
            if (
                action := Label.try_get_default(key, defaults_action, None)
            ) not in self.runtime.action_name_to_id:
                raise RuntimeError(f"ERROR illegal action {key} in {defaults_action}")
            entry[Label.action] = action
        del self.config[Label.setup]

    def handle_invalid_address(self) -> None:
        """Handle invalid address."""
        for entry in Label.try_get(Label.invalid, self.config):
            if isinstance(entry, int):
                entry = [entry, entry]
            for i in range(entry[0], entry[1] + 1):
                if i >= self.runtime.register_count:
                    raise RuntimeError(
                        f'Error section "{Label.invalid}" addr {entry} out of range'
                    )
                reg = self.runtime.registers[i]
                reg.type = CellType.INVALID
        del self.config[Label.invalid]

    def handle_write_allowed(self) -> None:
        """Handle write allowed."""
        for entry in Label.try_get(Label.write, self.config):
            if isinstance(entry, int):
                entry = [entry, entry]
            for i in range(entry[0], entry[1] + 1):
                if i >= self.runtime.register_count:
                    raise RuntimeError(
                        f'Error section "{Label.write}" addr {entry} out of range'
                    )
                reg = self.runtime.registers[i]
                if reg.type == CellType.INVALID:
                    txt = f'ERROR Configuration invalid in section "write" register {i} not defined'
                    raise RuntimeError(txt)
                reg.access = True
        del self.config[Label.write]

    def handle_types(self) -> None:
        """Handle the different types."""
        for section, type_entry in self.config_types.items():
            if (layout := Label.try_get_default(section, self.config, None)) is None:
                continue
            for entry in layout:
                if not isinstance(entry, dict):
                    entry = {Label.addr: entry}
                regs = Label.try_get(Label.addr, entry)
                if not isinstance(regs, list):
                    regs = [regs, regs]
                start = regs[0]
                if (stop := regs[1]) >= self.runtime.register_count:
                    raise RuntimeError(f'Error "{section}" {start}, {stop} illegal')
                getattr(self, "handle_type")(
                    CellType[section.upper()],
                    start,
                    stop + 1,
                    entry.get(Label.value, type_entry[Label.value]),
                    self.runtime.action_name_to_id[
                        entry.get(Label.action, type_entry[Label.action])
                    ],
                    entry.get(Label.parameters, None),
                )
            del self.config[section]

    def handle_repeat(self) -> None:
        """Handle repeat."""
        for entry in Label.try_get(Label.repeat, self.config):
            addr = Label.try_get(Label.addr, entry)
            copy_start = addr[0]
            copy_end = addr[1]
            copy_inx = copy_start - 1
            addr_to = Label.try_get(Label.repeat_to, entry)
            for inx in range(addr_to[0], addr_to[1] + 1):
                copy_inx = copy_start if copy_inx >= copy_end else copy_inx + 1
                if inx >= self.runtime.register_count:
                    raise RuntimeError(
                        f'Error section "{Label.repeat}" entry {entry} out of range'
                    )
                self.runtime.registers[inx] = dataclasses.replace(
                    self.runtime.registers[copy_inx]
                )
        del self.config[Label.repeat]

    def setup(
        self,
        config: dict[str, Any],
        custom_actions: dict[str, Callable[..., Any]] | None,
    ) -> None:
        """Load layout from dict with json structure."""
        actions = {
            Label.increment: self.runtime.action_increment,
            Label.random: self.runtime.action_random,
            Label.reset: self.runtime.action_reset,
            Label.timestamp: self.runtime.action_timestamp,
            Label.uptime: self.runtime.action_uptime,
        }
        if custom_actions:
            actions.update(custom_actions)

        self.runtime.action_id_to_name = [Label.none]
        self.runtime.action_methods = [None]
        for i, (key, method) in enumerate(actions.items(), start=1):
            self.runtime.action_name_to_id[key] = i
            self.runtime.action_id_to_name.append(key)
            self.runtime.action_methods.append(method)
        self.runtime.action_name_to_id.update({None: 0})

        self.config = config
        self.handle_setup_section()
        self.handle_invalid_address()
        self.handle_types()
        self.handle_write_allowed()
        self.handle_repeat()
        if self.config:
            raise RuntimeError(f"INVALID key in setup: {self.config}")


class ModbusSimulatorContext:
    """Modbus simulator.

    :param config: A dict with structure as shown below.
    :param actions: A dict with "<name>": <function> structure.
    :raises RuntimeError: if json contains errors (msg explains what)

    It builds and maintains a virtual copy of a device, with simulation of
    device specific functions.

    The device is described in a dict, user supplied actions will
    be added to the builtin actions.

    It is used in conjunction with a pymodbus server.

    Example::

        store = ModbusSimulatorContext(<config dict>, <actions dict>)
        StartAsyncTcpServer(<host>, context=store)

        Now the server will simulate the defined device with features like:

        - invalid addresses
        - write protected addresses
        - optional control of access for string, uint32, bit/bits
        - builtin actions for e.g. reset/datetime, value increment by read
        - custom actions

    Description of the json file or dict to be supplied::

        {
            "setup": {
                "di size": 0,  --> Size of discrete input block (8 bit)
                "co size": 0,  --> Size of coils block (8 bit)
                "ir size": 0,  --> Size of input registers block (16 bit)
                "hr size": 0,  --> Size of holding registers block (16 bit)
                "shared blocks": True,  --> share memory for all blocks (largest size wins)
                "defaults": {
                    "value": {  --> Initial values (can be overwritten)
                        "bits": 0x01,
                        "uint16": 122,
                        "uint32": 67000,
                        "float32": 127.4,
                        "string": " ",
                    },
                    "action": {  --> default action (can be overwritten)
                        "bits": None,
                        "uint16": None,
                        "uint32": None,
                        "float32": None,
                        "string": None,
                    },
                },
                "type exception": False,  --> return IO exception if read/write on non boundary
            },
            "invalid": [  --> List of invalid addresses, IO exception returned
                51,                --> single register
                [78, 99],         --> start, end registers, repeated as needed
            ],
            "write": [   --> allow write, efault is ReadOnly
                [5, 5]  --> start, end bytes, repeated as needed
            ],
            "bits": [  --> Define bits (1 register == 2 bytes)
                [30, 31],  --> start, end registers, repeated as needed
                {"addr": [32, 34], "value": 0xF1},  --> with value
                {"addr": [35, 36], "action": "increment"},  --> with action
                {"addr": [37, 38], "action": "increment", "value": 0xF1}  --> with action and value
                {"addr": [37, 38], "action": "increment", "parameters": {"min": 0, "max": 100}}  --> with action with arguments
            ],
            "int16" / "uint16": [  --> Define 16 bit integers (1 register == 2 bytes)
                --> same as type_bits
            ],
            "int32" / "uint32": [  --> Define 32 bit integers (2 registers == 4 bytes)
                --> same as type_bits
            ],
            "int64" / "uint64": [  --> Define 64 bit integers (4 registers == 8 bytes)
                --> same as type_bits
            ],
            "float32": [  --> Define 32 bit floats (2 registers == 4 bytes)
                --> same as type_bits
            ],
            "string": [  --> Define strings (variable number of registers (each 2 bytes))
                [21, 22],  --> start, end registers, define 1 string
                {"addr": 23, 25], "value": "ups"},  --> with value
                {"addr": 26, 27], "action": "user"},  --> with action
                {"addr": 28, 29], "action": "", "value": "user"}  --> with action and value
            ],
            "repeat": [ --> allows to repeat section e.g. for n devices
                {"addr": [100, 200], "to": [50, 275]}   --> Repeat registers 100-200 to 50+ until 275
            ]
        }
    """

    #: Control block of this device, listen only and the counters live here.
    mcb: ModbusControlBlock

    # --------------------------------------------
    # External interfaces
    # --------------------------------------------
    start_time = int(datetime.now().timestamp())

    def __init__(
        self,
        config: dict[str, Any],
        custom_actions: dict[str, Callable[..., Any]] | None,
    ) -> None:
        """Initialize."""
        self.mcb = ModbusControlBlock()
        self.registers: list[Cell] = []
        self.fc_offset: dict[int, int] = {}
        self.register_count = 0
        self.type_exception = False
        self.action_name_to_id: dict[str, int] = {}
        self.action_id_to_name: list[str] = []
        self.action_methods: list[Callable[..., Any]] = []
        if config:
            Setup(self).setup(config, custom_actions)
        Log.warning(
            "ModbusSimulatorContext is deprecated "
            "and will be removed in v4.\n"
            "Please convert to SimData/SimDevice.\n"
            "Please read https://pymodbus.readthedocs.io/en/dev/source/upgrade_40.html#convert-to-simdata-simdevice"
        )

    # --------------------------------------------
    # Simulator server interface
    # --------------------------------------------
    def getMCB(self) -> ModbusControlBlock:
        """Return the control block of this device."""
        return self.mcb

    def get_text_register(self, register: int) -> tuple[str, TextCell]:
        """Get raw register."""
        reg = self.registers[register]
        text_cell = TextCell()
        text_cell.type = CellType(reg.type).name.lower()
        text_cell.access = str(reg.access)
        text_cell.count_read = str(reg.count_read)
        text_cell.count_write = str(reg.count_write)
        text_cell.action = self.action_id_to_name[reg.action]
        if reg.action_parameters:
            text_cell.action = f"{text_cell.action}({reg.action_parameters})"
        if reg.type in [CellType.INVALID, CellType.UINT16, CellType.NEXT]:
            text_cell.value = str(reg.value)
            build_len = 0
        elif reg.type == CellType.BITS:
            text_cell.value = hex(reg.value)
            build_len = 0
        elif reg.type == CellType.STRING:
            j = register + 1
            while j < len(self.registers) and self.registers[j].type == CellType.NEXT:
                j += 1
            value_bytes = b"".join(
                cell.value.to_bytes(2, "big") for cell in self.registers[register:j]
            )
            text_cell.value = str(value_bytes, encoding="utf-8", errors="ignore")
            build_len = j - register
        else:
            build_len = CellType.register_count(reg.type)
            text_cell.value = str(
                self.build_value_from_registers(
                    self.registers[register : register + build_len], reg.type
                )
            )

        reg_txt = (
            f"{register}-{register + build_len - 1}" if build_len else f"{register}"
        )
        return reg_txt, text_cell

    # --------------------------------------------
    # Modbus server interface
    # --------------------------------------------

    _write_func_code = (5, 6, 15, 16, 22, 23)
    _bits_func_code = (1, 2, 5, 15)

    def loop_validate(self, address: int, end_address: int, fx_write: bool) -> bool:
        """Validate entry in loop.

        :meta private:
        """
        if fx_write and not all(
            reg.access for reg in self.registers[address:end_address]
        ):
            return False

        i = address
        while i < end_address:
            reg = self.registers[i]

            if reg.type == CellType.INVALID:
                return False

            if not self.type_exception:
                i += 1
                continue

            if reg.type == CellType.NEXT:
                return False

            # Handle registers with unknown length
            if reg.type in (CellType.STRING, CellType.NEXT):
                return all(
                    self.registers[j].type == CellType.NEXT
                    for j in range(i + 1, end_address)
                )
            step = CellType.register_count(reg.type)

            # Perform a single bounds check for multi-register types
            if i + step - 1 >= end_address:
                return False

            i += step

        return True

    def validate(self, func_code: int, address: int, count: int = 1) -> bool:
        """Check to see if the request is in range.

        :meta private:
        """
        if func_code in self._bits_func_code:
            # Bit count, correct to register count
            count = (address % WORD_SIZE + count + WORD_SIZE - 1) // WORD_SIZE
            address //= 16

        real_address = self.fc_offset[func_code] + address
        if real_address < 0 or real_address + count > self.register_count:
            return False

        fx_write = func_code in self._write_func_code
        return self.loop_validate(real_address, real_address + count, fx_write)

    async def async_OLD_getValues(
        self, func_code: int, address: int, count: int = 1
    ) -> list[int] | list[bool] | ExcCodes:
        """Return the requested values of the datastore.

        :meta private:
        """
        # FC23 only writes to its write range, validate the read range as FC3.
        if not self.validate(3 if func_code == 23 else func_code, address, count):
            return ExcCodes.ILLEGAL_ADDRESS
        result = []
        if func_code not in self._bits_func_code:
            real_address = self.fc_offset[func_code] + address
            for i in range(real_address, real_address + count):
                reg = self.registers[i]
                parameters = reg.action_parameters if reg.action_parameters else {}
                if reg.action:
                    self.action_methods[reg.action](self.registers, i, **parameters)

                self.registers[i].count_read += 1
                result.append(reg.value)
        else:
            # bit access
            real_address = self.fc_offset[func_code] + address // 16
            bit_index = address % 16
            reg_count = (count + bit_index + 15) // 16
            for i in range(real_address, real_address + reg_count):
                reg = self.registers[i]
                if reg.action:
                    parameters = reg.action_parameters or {}
                    self.action_methods[reg.action](self.registers, i, **parameters)
                self.registers[i].count_read += 1
                while count and bit_index < 16:
                    result.append(bool(reg.value & (2**bit_index)))
                    count -= 1
                    bit_index += 1
                bit_index = 0
        return result

    async def async_OLD_setValues(
        self, func_code: int, address: int, values: Sequence[int] | Sequence[bool]
    ) -> ExcCodes | None:
        """Set the requested values of the datastore.

        :meta private:
        """
        if not self.validate(func_code, address, len(values)):
            return ExcCodes.ILLEGAL_ADDRESS
        if func_code not in self._bits_func_code:
            real_address = self.fc_offset[func_code] + address
            for value in values:
                self.registers[real_address].value = value
                self.registers[real_address].count_write += 1
                real_address += 1
            return None

        # bit access
        real_address = self.fc_offset[func_code] + int(address / 16)
        bit_index = address % 16
        for value in values:
            bit_mask = 2**bit_index
            if bool(value):
                self.registers[real_address].value |= bit_mask
            else:
                self.registers[real_address].value &= ~bit_mask
            self.registers[real_address].count_write += 1
            bit_index += 1
            if bit_index == 16:
                bit_index = 0
                real_address += 1
        return None

    # --------------------------------------------
    # Internal action methods
    # --------------------------------------------

    @classmethod
    def action_random(
        cls,
        registers: list[Cell],
        inx: int,
        minval: int | float = 1,
        maxval: int | float = 65535,
    ) -> None:
        """Update with random value.

        :meta private:
        """
        new_values: list[int] = []
        celltype = registers[inx].type
        maxval = min(maxval, NUMBER_TYPES[celltype].maximum)
        if CellType.is_int(celltype):
            new_values = cls.build_registers_from_value(
                random.randint(int(minval), int(maxval)), celltype
            )
        else:
            new_values = cls.build_registers_from_value(
                random.uniform(float(minval), float(maxval)), celltype
            )

        for i, value in enumerate(new_values):
            registers[inx + i].value = value

    @classmethod
    def action_increment(
        cls,
        registers: list[Cell],
        inx: int,
        minval: int | float | None = None,
        maxval: int | float = 0,
    ) -> None:
        """Increment value reset with overflow.

        maxval 0 means not set, the limit is then the maximum of the cell type.

        :meta private:
        """
        celltype = registers[inx].type
        reg_count = CellType.register_count(celltype)
        value = cls.build_value_from_registers(
            registers[inx : inx + reg_count], celltype
        )
        type_maximum = NUMBER_TYPES[celltype].maximum
        maxval = min(maxval or type_maximum, type_maximum)
        value += 1
        if value > maxval:
            value = minval or 0
        if minval is not None and value < minval:
            value = minval

        new_values = cls.build_registers_from_value(value, celltype)
        for i, value in enumerate(new_values):
            registers[inx + i].value = value

    @classmethod
    def action_timestamp(
        cls, registers: list[Cell], inx: int, **_parameters: Any
    ) -> None:
        """Set current time.

        :meta private:
        """
        system_time = datetime.now()
        registers[inx].value = system_time.year
        registers[inx + 1].value = system_time.month - 1
        registers[inx + 2].value = system_time.day
        registers[inx + 3].value = system_time.weekday() + 1
        registers[inx + 4].value = system_time.hour
        registers[inx + 5].value = system_time.minute
        registers[inx + 6].value = system_time.second

    @classmethod
    def action_reset(
        cls, _registers: list[Cell], _inx: int, **_parameters: Any
    ) -> None:
        """Reboot server.

        :meta private:
        """
        raise RuntimeError("RESET server")

    @classmethod
    def action_uptime(cls, registers: list[Cell], inx: int, **_parameters: Any) -> None:
        """Return uptime in seconds.

        :meta private:
        """
        value = int(datetime.now().timestamp()) - cls.start_time + 1

        new_values = cls.build_registers_from_value(value, registers[inx].type)
        for i, value in enumerate(new_values):
            registers[inx + i].value = value

    # --------------------------------------------
    # Internal helper methods
    # --------------------------------------------

    @classmethod
    def build_registers_from_value(
        cls, value: int | float | str, celltype: CellType
    ) -> list[int]:
        """Build registers from a number."""
        reg_count = CellType.register_count(celltype)
        regs = [0] * reg_count
        number = int(value) if CellType.is_int(celltype) else value
        value_bytes = struct.pack(NUMBER_TYPES[celltype].struct_format, number)

        for i in range(reg_count):
            regs[i] = int.from_bytes(value_bytes[i * 2 : (i * 2) + 2], "big")
        return regs

    @classmethod
    def build_value_from_registers(
        cls, registers: list[Cell] | list[int], celltype: CellType
    ) -> int | float:
        """Build a number from registers."""
        value_bytes: bytes = b""
        for i in range(CellType.register_count(celltype)):
            reg = registers[i]
            if isinstance(reg, Cell):
                value_bytes += int.to_bytes(reg.value, 2, "big")
            else:
                value_bytes += int.to_bytes(reg, 2, "big")

        value: int | float = struct.unpack(
            NUMBER_TYPES[celltype].struct_format, value_bytes
        )[0]
        return value
