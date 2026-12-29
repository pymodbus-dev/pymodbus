#!/usr/bin/env python3
"""Read an Eastron SDM120 energy meter, or simulate one.

The SDM120 (and similar single-phase SDM meters) exposes measurements
as 32-bit IEEE 754 floats in input registers, so this example uses
function code 0x04 (read_input_registers) and decodes each pair with
``convert_from_registers``. Each value occupies two registers.

Register addresses in the meter manual are zero-based; some manuals list
them in the 3xxxx notation instead (for example 30001 for voltage). The
address passed to pymodbus is the manual value minus 30001.

Wiring and defaults:

- RS485 A/B from the meter to a USB/RS485 adapter; pass its device as
  ``--port`` (for example ``/dev/ttyUSB0`` or ``COM3``).
- The meter factory defaults are device id 1 and 2400 baud. If your
  meter was reconfigured, pass ``--device-id`` and ``--baudrate``.

Example:
    python examples/contrib/energy_meter_sdm120.py --port /dev/ttyUSB0

Simulator:
    The same file can also simulate an SDM120, which is handy for
    testing client code when no meter is available. With ``--simulate``
    it serves the same register map (``MEASUREMENTS``) over Modbus TCP
    with electrically consistent values, and the imported energy slowly
    increases. Add ``--check`` to read the simulated values back and
    verify them, then exit.

    python examples/contrib/energy_meter_sdm120.py --simulate
    python examples/contrib/energy_meter_sdm120.py --simulate --check

Always check the register map against the manual for your exact meter
variant before relying on the readings; other meters may use different
addresses, scaling, or word order.
"""

from __future__ import annotations

import argparse
import asyncio
import struct
import sys

from pymodbus import DataType, SimData, SimDevice
from pymodbus.client import AsyncModbusTcpClient, ModbusSerialClient
from pymodbus.exceptions import ModbusException
from pymodbus.server import ModbusTcpServer


# (label, zero-based input register address, unit)
MEASUREMENTS = [
    ("Voltage", 0, "V"),
    ("Current", 6, "A"),
    ("Active power", 12, "W"),
    ("Apparent power", 18, "VA"),
    ("Reactive power", 24, "var"),
    ("Power factor", 30, ""),
    ("Frequency", 70, "Hz"),
    ("Imported energy", 72, "kWh"),
    ("Exported energy", 74, "kWh"),
]

# Electrically consistent values served by the simulator, keyed by
# measurement label so the register map above is defined only once:
# apparent power is voltage * current, active power also uses the
# power factor, and reactive power follows from those two.
SIMULATED_VALUES = {
    "Voltage": 230.4,
    "Current": 2.5,
    "Active power": 529.92,
    "Apparent power": 576.0,
    "Reactive power": 225.84,
    "Power factor": 0.92,
    "Frequency": 49.98,
    "Imported energy": 1234.56,
    "Exported energy": 12.34,
}


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Read an SDM120 meter, or simulate one with --simulate."
    )
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="simulate an SDM120 over Modbus TCP instead of reading a meter",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="with --simulate, read the simulated values back, verify "
        "them, and exit",
    )
    parser.add_argument(
        "--port",
        help="serial port of the RS485 adapter, e.g. /dev/ttyUSB0 or COM3 "
        "(required unless --simulate is used)",
    )
    parser.add_argument(
        "--baudrate", type=int, default=2400, help="serial baud rate (default: 2400)"
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="simulator bind address (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--tcp-port",
        type=int,
        default=5020,
        help="simulator TCP port (default: 5020)",
    )
    parser.add_argument(
        "--device-id", type=int, default=1, help="Modbus device id (default: 1)"
    )
    parser.add_argument(
        "--timeout", type=float, default=1.0, help="timeout in seconds (default: 1.0)"
    )
    args = parser.parse_args()
    if args.check and not args.simulate:
        parser.error("--check can only be used with --simulate")
    if not args.simulate and not args.port:
        parser.error("--port is required unless --simulate is used")
    return args


def read_float32(client: ModbusSerialClient, address: int, device_id: int) -> float:
    """Read one float32 measurement from two input registers."""
    result = client.read_input_registers(address, count=2, device_id=device_id)
    if result.isError():
        raise ModbusException(f"error reading register {address}: {result}")
    return client.convert_from_registers(result.registers, DataType.FLOAT32)


def run_client(args: argparse.Namespace) -> int:
    """Read and print the measurements from a real meter."""
    client = ModbusSerialClient(
        args.port,
        baudrate=args.baudrate,
        bytesize=8,
        parity="N",
        stopbits=1,
        timeout=args.timeout,
    )
    if not client.connect():
        print(f"Could not connect to {args.port}", file=sys.stderr)
        return 1
    try:
        for label, address, unit in MEASUREMENTS:
            value = read_float32(client, address, args.device_id)
            suffix = f" {unit}" if unit else ""
            print(f"{label}: {value:.3f}{suffix}")
    except ModbusException as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        client.close()
    return 0


def build_device(device_id: int) -> SimDevice:
    """Build a simulated SDM120 device from the shared register map."""
    simdata = [
        SimData(address, SIMULATED_VALUES[label], datatype=DataType.FLOAT32)
        for label, address, _unit in MEASUREMENTS
    ]
    return SimDevice(device_id, simdata)


async def update_imported_energy(server: ModbusTcpServer, device_id: int) -> None:
    """Slowly increase the imported energy, as a real meter would."""
    address = next(
        address for label, address, _unit in MEASUREMENTS if label == "Imported energy"
    )
    energy = SIMULATED_VALUES["Imported energy"]
    power_kw = SIMULATED_VALUES["Active power"] / 1000
    while True:
        await asyncio.sleep(1)
        energy += power_kw / 3600
        registers = list(struct.unpack(">HH", struct.pack(">f", energy)))
        await server.async_setValues(device_id, 0x04, address, registers)


async def check_simulator(host: str, tcp_port: int, device_id: int) -> bool:
    """Read the simulated values back and verify them."""
    client = AsyncModbusTcpClient(host, port=tcp_port)
    await client.connect()
    ok = True
    try:
        for label, address, unit in MEASUREMENTS:
            expected = SIMULATED_VALUES[label]
            result = await client.read_input_registers(
                address, count=2, device_id=device_id
            )
            if result.isError():
                print(f"{label}: error {result}")
                ok = False
                continue
            value = client.convert_from_registers(result.registers, DataType.FLOAT32)
            suffix = f" {unit}" if unit else ""
            print(f"{label}: {value:.3f}{suffix} (expected {expected:.3f}{suffix})")
            if abs(value - expected) > max(0.01, abs(expected) * 0.001):
                ok = False
    finally:
        client.close()
    return ok


async def run_simulator(args: argparse.Namespace) -> int:
    """Serve the simulated SDM120 over Modbus TCP."""
    server = ModbusTcpServer(
        build_device(args.device_id), address=(args.host, args.tcp_port)
    )
    update_task = asyncio.create_task(update_imported_energy(server, args.device_id))
    print(
        f"Simulating SDM120 (device id {args.device_id}) "
        f"on {args.host}:{args.tcp_port}"
    )
    try:
        if args.check:
            serve_task = asyncio.create_task(server.serve_forever())
            try:
                await asyncio.sleep(0.5)
                ok = await check_simulator(args.host, args.tcp_port, args.device_id)
            finally:
                serve_task.cancel()
            print("Check passed" if ok else "Check failed")
            return 0 if ok else 1
        print("Press Ctrl+C to stop")
        await server.serve_forever()
        return 0
    finally:
        update_task.cancel()


def main() -> int:
    """Run the example."""
    args = parse_args()
    if args.simulate:
        try:
            return asyncio.run(run_simulator(args))
        except KeyboardInterrupt:
            return 0
    return run_client(args)


if __name__ == "__main__":
    sys.exit(main())
