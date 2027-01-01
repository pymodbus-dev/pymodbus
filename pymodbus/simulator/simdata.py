"""Simulator data model classes."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import TypeAlias

from .simutils import DataType, SimUtils


SimValueType: TypeAlias = (
    int
    | float
    | str
    | bytes
    | list[int]
    | list[float]
    | list[str]
    | list[bytes]
    | list[bool]
)

FLOAT32_MAX = 3.4028234663852886e38  # largest finite value of struct format "f"


@dataclass
class SimData:
    """Configure a group of continuous identical values/registers.

    **Examples**:

    .. code-block:: python

        SimData(
            address=100,
            count=5,
            values=12345678,
            datatype=DataType.INT32
        )
        SimData(
            address=100,
            values=[1, 2, 3, 4, 5],
            datatype=DataType.INT32
        )

    Each SimData defines 5 INT32 in total 10 registers (address 100-109)


    .. code-block:: python

        SimData(
            address=0,
            count=1000,
            values=0x1234,
            datatype=DataType.REGISTERS
        )

    Defines a range of registers (addresses) 0..999 each with the value 0x1234.


    .. code-block:: python

        SimData(
            address=0,
            count=1000,
            datatype=DataType.REGISTERS,
            invalid=True
        )

    Defines a range of registers (addresses) 0..999 each marked as invalid.

    .. code-block:: python

        SimData(
            address=100,
            count=16,
            values=True,
            datatype=DataType.BITS
        )
        SimData(
            address=100,
            values=[True] * 16,
            datatype=DataType.BITS
        )
        SimData(
            address=100,
            values=0xffff,
            datatype=DataType.REGISTERS
        )
        SimData(
            address=100,
            values=[0xffff],
            datatype=DataType.REGISTERS
        )

    Each SimData defines 16 BITS (coils), with value True.

    .. code-block:: python

        SimData(
            address=100,
            count=16,
            values=15,
            datatype=DataType.INVALID
        )

    Is shorthand for (and silently converted in SimData):

    .. code-block:: python

        SimData(
            address=100,
            count=16,
            values=15,
            datatype=DataType.REGISTERS,
            invalid=True
        )


    In shared mode (coil and discrete inputs requests):
        - address refers to the register, with use_bit_addressing=False on the device
          Individual bits within the register cannot be addressed,
          unless "use_bit_addressing" is set on the device.
        - address refers to the bit, with use_bit_addressing=True on the device
          register address is calculated as address / 16
          so address=20 refers to register 1, bit 5
          Individual bits within the register can be addressed,

    In non-shared mode (coil and discrete inputs requests)
        - address refers to the bit.

    shared / non-shared mode is defined in SimDevice, SimData is identical in both modes.
    """

    #: Address of first register, starting with 0 (identical to the requests)
    address: int

    #: Count of datatype e.g.
    #:
    #:    - count=3 datatype=DataType.REGISTERS is 3 registers.
    #:    - count=3 datatype=DataType.INT32 is 6 registers.
    #:    - count=1 datatype=DataType.STRING, values="ABCD" is 2 registers
    #:    - count=2 datatype=DataType.STRING, values="ABCD" is 4 registers
    #:
    #: if values= is a list, count will be applied to the whole list, e.g.
    #:
    #:    - count=3 datatype=DataType.REGISTERS values=[3,2] is 6 registers.
    #:    - count=3 datatype=DataType.INT32 values=[3,2] is 12 registers.
    #:    - count=2 datatype=DataType.STRING, values=["ABCD", 'EFGH'] is 8 registers
    count: int = 1

    #: Value/Values of datatype,
    #: will automatically be converted to registers, according to datatype.
    values: SimValueType | None = None

    #: Used to check access and convert value to/from registers or mark as invalid.
    datatype: DataType = DataType.REGISTERS

    #: String encoding
    #: Used to convert a SimData(DataType.STRING) to registers.
    string_encoding: str = "utf-8"

    #: Mark address(es) as readonly.
    readonly: bool = False

    #: Mark address(es) as invalid.
    invalid: bool = False

    def __check_values(self) -> None:
        """Check all parameters."""
        x_datatype, x_struct, _x_len = SimUtils.DATATYPE_STRUCT[self.datatype]
        if self.values is None:
            self.values = {
                int: 0,
                bool: False,
                float: 0.0,
                str: "XX",
            }[x_datatype]

        x_values = self.values if isinstance(self.values, list) else [self.values]
        if self.datatype == DataType.BITS:
            x_datatype = bool if isinstance(x_values[0], bool) else int
        for x_value in x_values:
            if self.datatype == DataType.BITS:
                if x_datatype == int:
                    if not isinstance(x_value, int) or isinstance(x_value, bool):
                        raise TypeError(f"values= {x_value} int and bool cannot be mixed")
                    if not 0 <= x_value <= 65535:
                        raise TypeError(f"values wrong: 0 <= {x_value} <= 65535")
                    continue
                if not isinstance(x_value, bool):
                    raise TypeError(f"values= {x_value} int and bool cannot be mixed")
                continue
            if not isinstance(x_value, x_datatype):
                raise TypeError(f"values= {x_value} is not {x_datatype!s}")
            if self.datatype == DataType.STRING:
                if not x_value:
                    raise TypeError("values= cannot contain empty string")
                continue
            try:
                struct.pack(x_struct, x_value)
            except (struct.error, OverflowError) as exc:
                raise TypeError(
                    f"values= {x_value} too big for {x_datatype!s}"
                ) from exc


    def __post_init__(self) -> None:
        """Define a group of registers."""
        if not isinstance(self.address, int) or not 0 <= self.address <= 65535:
            raise TypeError("0 <= address < 65535")
        if not isinstance(self.count, int) or not 1 <= self.count <= 65536:
            raise TypeError("1 <= count < 65536")
        if not isinstance(self.datatype, DataType):
            raise TypeError("datatype= must by a DataType")
        if self.datatype == DataType.INVALID:
            self.datatype = DataType.REGISTERS
            self.invalid = True
        if isinstance(self.values, list) and not self.values:
            raise TypeError("values= list cannot be empty")
        try:
            "test string".encode(self.string_encoding)
        except (UnicodeEncodeError, LookupError) as exc:
            raise TypeError("string_encoding= not valid") from exc
        self.__check_values()
