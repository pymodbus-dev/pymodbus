#!/usr/bin/env python3
"""Modbus Frame Generator Example.

This example shows how to use ModbusFrameGenerator to create and parse
Modbus frames without actual communication.
"""

from pymodbus.client import ModbusFrameGenerator
from pymodbus.framer import FramerType


def run_frame_generator():
    """Run frame generator example."""
    print("### Modbus Frame Generator Example ###")

    for kind in (FramerType.RTU, FramerType.ASCII, FramerType.SOCKET):
        with ModbusFrameGenerator(framer=kind, dev_id=1) as generator:
            print("\n1. Generate Request Frames:\n" + "-" * 40)

            # Read Coils Request (FC=1)
            print("Read Coils (addr=100, count=8):")
            read_coils_frame = generator.read_coils(address=100, count=8)
            print(f"  {kind} Frame request: {read_coils_frame[0].hex()}")
            print(f"  {kind} Frame response: {read_coils_frame[1].hex()}")

            # Write Single Coil Request (FC=5)
            print("\nWrite Single Coil (addr=100, value=ON):")
            write_coil_frame = generator.write_coil(address=100, value=True)
            print(f"  {kind} Frame request: {write_coil_frame[0].hex()}")
            print(f"  {kind} Frame response: {write_coil_frame[1].hex()}")

            # Read Holding Registers Request (FC=3)
            print("\nRead Holding Registers (addr=100, count=2):")
            read_regs_frame = generator.read_holding_registers(address=100, count=2)
            print(f"  {kind} Frame request: {read_regs_frame[0].hex()}")
            print(f"  {kind} Frame response: {read_regs_frame[1].hex()}")

            # Write Single Register Request (FC=6)
            print("\nWrite Single Register (addr=100, value=1234):")
            write_reg_frame = generator.write_register(address=100, value=1234)
            print(f"  {kind} Frame request: {write_reg_frame[0].hex()}")
            print(f"  {kind} Frame response: {write_reg_frame[1].hex()}")

            print("\n2. Parse Response Frames:\n" + "-" * 40)

            # Parse Read Coils
            pdu_req = generator.parse_request(read_coils_frame[0])
            pdu_resp = generator.parse_response(read_coils_frame[1])
            print(f"Read Coils Request raw: {read_coils_frame[0].hex()} and ")
            print(f"           Decoded: {pdu_req}")
            print(f"Read Coils Response raw: {read_coils_frame[1].hex()} and ")
            print(f"           Decoded: {pdu_resp}")

            # Parse Read Holding Registers Response (with CRC)
            pdu_req = generator.parse_request(read_regs_frame[0])
            pdu_resp = generator.parse_response(read_regs_frame[1])
            print(f"Read Registers Request raw: {read_regs_frame[0].hex()} and ")
            print(f"           Decoded: {pdu_req}")
            print(f"Read Registers Response raw: {read_regs_frame[1].hex()} and ")
            print(f"           Decoded: {pdu_resp}")


if __name__ == "__main__":
    run_frame_generator()
