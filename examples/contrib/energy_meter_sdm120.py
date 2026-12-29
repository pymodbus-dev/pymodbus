"""Read an Eastron SDM120 energy meter over Modbus RTU.

The SDM120 (and similar single-phase SDM meters) exposes its measurements
as 32-bit IEEE 754 floats in input registers, so they are read with
function code 0x04 (read_input_registers) and decoded with
``convert_from_registers``. Each value occupies two consecutive registers.

Register addresses in the meter manual are zero-based. Some manuals write
them in the 3xxxx notation instead (for example 30001), in which case the
address passed to pymodbus is the manual value minus 30001.

Wiring and defaults:

- RS485 A/B from the meter to a USB/RS485 adapter; the port is set with
  ``--port`` (for example ``/dev/ttyUSB0`` or ``COM3``).
- The meter factory defaults are device id 1 and 2400 baud, 8N1. If the
  meter was reconfigured, pass ``--device-id`` and ``--baudrate`` to match.

Example:
    python examples/contrib/energy_meter_sdm120.py --port /dev/ttyUSB0

Always check the register map against the manual for your exact meter
variant before relying on the readings; other meters may use different
addresses, scaling, or word order.
"""

from __future__ import annotations

import argparse

from pymodbus.client import ModbusSerialClient
from pymodbus.exceptions import ModbusException


# (label, zero-based input register address, unit)
# Addresses are from the SDM120 Modbus protocol register map.
MEASUREMENTS: tuple[tuple[str, int, str], ...] = (
    ("Voltage", 0x0000, "V"),
    ("Current", 0x0006, "A"),
    ("Active power", 0x000C, "W"),
    ("Apparent power", 0x0012, "VA"),
    ("Reactive power", 0x0018, "var"),
    ("Power factor", 0x001E, ""),
    ("Frequency", 0x0046, "Hz"),
    ("Import active energy", 0x0048, "kWh"),
    ("Export active energy", 0x004A, "kWh"),
)


def read_float32(
    client: ModbusSerialClient, address: int, device_id: int
) -> float:
    """Read one 32-bit float from two input registers."""
    response = client.read_input_registers(
        address, count=2, device_id=device_id
    )
    if response.isError():
        raise ModbusException(
            f"Reading register 0x{address:04X} failed: {response}"
        )
    return float(
        client.convert_from_registers(
            response.registers, client.DATATYPE.FLOAT32
        )
    )


def parse_args() -> argparse.Namespace:
    """Parse the command line arguments."""
    parser = argparse.ArgumentParser(
        description="Read an SDM120 energy meter over Modbus RTU."
    )
    parser.add_argument(
        "--port",
        required=True,
        help="serial port of the RS485 adapter, e.g. /dev/ttyUSB0 or COM3",
    )
    parser.add_argument(
        "--baudrate",
        type=int,
        default=2400,
        help="baud rate configured on the meter (default: %(default)s)",
    )
    parser.add_argument(
        "--device-id",
        type=int,
        default=1,
        help="Modbus device id of the meter (default: %(default)s)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=1.0,
        help="response timeout in seconds (default: %(default)s)",
    )
    return parser.parse_args()


def main() -> None:
    """Connect to the meter and print one set of readings."""
    args = parse_args()
    client = ModbusSerialClient(
        port=args.port,
        baudrate=args.baudrate,
        bytesize=8,
        parity="N",
        stopbits=1,
        timeout=args.timeout,
    )
    if not client.connect():
        raise SystemExit(f"Could not open serial port {args.port}")
    try:
        for label, address, unit in MEASUREMENTS:
            value = read_float32(client, address, args.device_id)
            suffix = f" {unit}" if unit else ""
            print(f"{label}: {value:.3f}{suffix}")
    except ModbusException as exc:
        raise SystemExit(str(exc)) from exc
    finally:
        client.close()


if __name__ == "__main__":
    main()
