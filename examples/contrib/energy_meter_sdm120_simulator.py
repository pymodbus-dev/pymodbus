#!/usr/bin/env python3
"""Simulate an Eastron SDM120 energy meter over Modbus TCP.

This is a companion to ``energy_meter_sdm120.py``: it serves the same
input registers (IEEE-754 float32, big-endian word order) that the
client example reads, so the client can be tried without meter
hardware or an RS485 adapter.

The simulated load is electrically consistent:

- voltage: 230.4 V, current: 2.5 A, power factor: 0.92
- active power: 230.4 * 2.5 * 0.92 = 529.92 W
- apparent power: 230.4 * 2.5 = 576 VA
- reactive power: sqrt(576**2 - 529.92**2) = 225.91 var
- frequency: 49.98 Hz

Imported energy starts at 1234.56 kWh and increases once per second
by the energy used at the simulated active power.

Run the simulator (default 127.0.0.1:5020, device id 1):

    python energy_meter_sdm120_simulator.py

Then, in another terminal, point a client at it, for example the
SDM120 client example adapted to Modbus TCP, or use the built-in
self-check, which starts the simulator, reads every register back
with an async TCP client and verifies the values:

    python energy_meter_sdm120_simulator.py --check
"""

import argparse
import asyncio
import logging
import math
import struct

from pymodbus import DataType, SimData, SimDevice
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.server import ModbusTcpServer


_logger = logging.getLogger(__name__)

VOLTAGE = 230.4
CURRENT = 2.5
POWER_FACTOR = 0.92
ACTIVE_POWER = VOLTAGE * CURRENT * POWER_FACTOR
APPARENT_POWER = VOLTAGE * CURRENT
REACTIVE_POWER = math.sqrt(APPARENT_POWER**2 - ACTIVE_POWER**2)
FREQUENCY = 49.98
IMPORT_KWH = 1234.56
EXPORT_KWH = 0.0

# name: (register address, value, unit), as in energy_meter_sdm120.py
REGISTERS = {
    "voltage": (0x0000, VOLTAGE, "V"),
    "current": (0x0006, CURRENT, "A"),
    "active_power": (0x000C, ACTIVE_POWER, "W"),
    "apparent_power": (0x0012, APPARENT_POWER, "VA"),
    "reactive_power": (0x0018, REACTIVE_POWER, "var"),
    "power_factor": (0x001E, POWER_FACTOR, ""),
    "frequency": (0x0046, FREQUENCY, "Hz"),
    "import_energy": (0x0048, IMPORT_KWH, "kWh"),
    "export_energy": (0x004A, EXPORT_KWH, "kWh"),
}


def build_device(device_id: int) -> SimDevice:
    """Build the simulated SDM120 device."""
    simdata = [
        SimData(address, value, datatype=DataType.FLOAT32)
        for address, value, _unit in REGISTERS.values()
    ]
    return SimDevice(device_id, simdata)


def float32_registers(value: float) -> list[int]:
    """Encode a float as two big-endian Modbus registers."""
    packed = struct.pack(">f", value)
    return [
        int.from_bytes(packed[0:2], "big"),
        int.from_bytes(packed[2:4], "big"),
    ]


async def update_energy(server: ModbusTcpServer, device_id: int) -> None:
    """Increase imported energy once per second."""
    import_kwh = IMPORT_KWH
    address = REGISTERS["import_energy"][0]
    while True:
        await asyncio.sleep(1)
        import_kwh += ACTIVE_POWER / 1000 / 3600
        await server.async_setValues(
            device_id, 4, address, float32_registers(import_kwh)
        )


async def run_server(host: str, port: int, device_id: int) -> None:
    """Run the simulator until interrupted."""
    server = ModbusTcpServer(
        build_device(device_id), address=(host, port)
    )
    _logger.info(
        "SDM120 simulator on %s:%s, device id %s", host, port, device_id
    )
    update_task = asyncio.create_task(update_energy(server, device_id))
    try:
        await server.serve_forever()
    finally:
        update_task.cancel()


async def run_check(host: str, port: int, device_id: int) -> None:
    """Start the simulator and verify every register with a client."""
    server = ModbusTcpServer(
        build_device(device_id), address=(host, port)
    )
    server_task = asyncio.create_task(server.serve_forever())
    client = AsyncModbusTcpClient(host, port=port)
    try:
        await asyncio.sleep(0.5)
        await client.connect()
        for name, (address, expected, unit) in REGISTERS.items():
            response = await client.read_input_registers(
                address, count=2, device_id=device_id
            )
            if response.isError():
                raise RuntimeError(f"reading {name} failed: {response}")
            value = client.convert_from_registers(
                response.registers, client.DATATYPE.FLOAT32
            )
            print(f"{name:16s} {value:10.3f} {unit}")
            if not math.isclose(value, expected, rel_tol=1e-5):
                raise RuntimeError(
                    f"{name}: expected {expected}, got {value}"
                )
        print("SDM120 simulator check passed")
    finally:
        client.close()
        await server.shutdown()
        server_task.cancel()


def main() -> None:
    """Parse arguments and run the simulator or the self-check."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5020)
    parser.add_argument("--device-id", type=int, default=1)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify the simulator with a client and exit",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.check:
        asyncio.run(run_check(args.host, args.port, args.device_id))
    else:
        asyncio.run(run_server(args.host, args.port, args.device_id))


if __name__ == "__main__":
    main()
