#!/usr/bin/env python3
"""Pymodbus custom PDU example.

The following is an example of how to extend pymodbus with custom function codes

"""

import asyncio
import struct
from typing import Any, cast

from pymodbus import DefinePDU, FramerType, ModbusPdu
from pymodbus.client import AsyncModbusTcpClient as ModbusClient
from pymodbus.pdu import StoreGet, StoreSet
from pymodbus.server import ServerAsyncStop, StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice


# --------------------------------------------------------------------------- #
# create your custom message
# --------------------------------------------------------------------------- #
# The following is simply a read coil request that always reads 16 coils.
# Since the function code is already registered with the decoder,
# this will be decoded as a read coil response. If you implement a new
# method that is not currently implemented, you must register the request
# and response with the decorator @DefinePDU.add.
# --------------------------------------------------------------------------- #
@DefinePDU.add
class MyPdu(ModbusPdu):
    """Make private class."""

    function_code = 0x78

    def __init__(
        self,
        *args: Any,
        address: int | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize."""
        self.address: int = address if address is not None else -1
        self.count: int = 2
        super().__init__(*args, **kwargs)

    def verify(self) -> str | None:
        """Verify params."""
        if not 1 <= self.count <= self.MAX_COUNT:
            return f"Invalid count({self.count})"
        if self.is_request and not 0 <= self.address <= 65535:
            return f"Invalid address({self.address})"
        return None

    def __str__(self) -> str:
        """Build representation of pdu."""
        return (
            super().__str__()
            + f"address={self.address}, count={self.count}, registers={self.registers}"
        )

    def calculatePduSize(self, data: bytes) -> int:
        """Calculate the size of a PDU."""
        if (lx := len(data)) < 5:
            return 0
        if self.is_request:
            if lx < 6:
                return 0
            return 6
        return 0 if lx < (leff := int(data[2]) + 3) else leff

    def to_bytes(self) -> bytes:
        """Encode the message."""
        if text := self.verify():
            self.raiseExp(text)
        if self.is_request:
            return self.preamble() + struct.pack(">HH", self.address, self.count)
        result = struct.pack(">B", len(self.registers) * 2)
        for register in self.registers:
            result += struct.pack(">H", register)
        return self.preamble() + result

    def from_bytes(self, data: bytes) -> str | None:
        """Decode payload."""
        if self.is_request:
            self.address, self.count = struct.unpack(">HH", data[2:])
        else:
            if (byte_count := int(data[2])) + 3 != (x := len(data)):
                return f"byte_count {byte_count} > length of packet {x}"
            if byte_count % 2:
                return f"byte_count {byte_count} is not a multiple of 2"
            self.registers = []
            for i in range(3, byte_count + 3, 2):
                self.registers.append(struct.unpack(">H", data[i : i + 2])[0])
            self.count = len(self.registers)
        if text := self.verify():
            return text
        return None

    async def build_response(self, v_get: StoreGet, v_set: StoreSet) -> ModbusPdu:
        """Get bits from datastore."""
        self.is_request = False
        self.registers = cast(list[int], [21, 22])
        return self


# --------------------------------------------------------------------------- #
# execute the request with your client
# --------------------------------------------------------------------------- #
# using the with context, the client will automatically be connected
# and closed when it leaves the current scope.
# --------------------------------------------------------------------------- #


async def main(host="localhost", port=5020):
    """Run versions of read coil."""
    task = asyncio.create_task(
        StartAsyncTcpServer(
            context=SimDevice(
                0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)
            ),
            address=(host, port),
        )
    )
    await asyncio.sleep(0.1)
    async with ModbusClient(host=host, port=port, framer=FramerType.SOCKET) as client:
        await client.connect()

        rr = await client.read_holding_registers(15, count=2)
        assert not rr.isError()
        rr = await client.execute(False, MyPdu(True, 1, address=15))
        assert not rr.isError()

    await ServerAsyncStop()
    task.cancel()
    await task


if __name__ == "__main__":
    asyncio.run(main())
