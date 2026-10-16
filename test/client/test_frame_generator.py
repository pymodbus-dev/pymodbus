"""Test offline Modbus serial frame generation and decoding."""

from typing import cast

import pytest

from examples.frame_generator import run_frame_generator
from pymodbus.client import ModbusFrameGenerator
from pymodbus.framer import FramerType
from pymodbus.pdu import PDUexception
from pymodbus.pdu.data_message import PDUreadHoldingRegisters, PDUreadInputRegisters
from pymodbus.pdu.device import ModbusControlBlock


@pytest.mark.parametrize(
    ("kind", "expected", "response"),
    [
        (
            FramerType.RTU,
            bytes.fromhex("01040000000271cb"),
            bytes.fromhex("010304000a000b9bf6"),
        ),
        (FramerType.ASCII, b":010400000002F9\r\n", b":010304000A000BE3\r\n"),
    ],
)
def test_offline_framing(kind, expected, response, monkeypatch):
    """Build a request and decode a frame received from a different unit."""
    if kind == FramerType.ASCII:
        monkeypatch.setattr(ModbusControlBlock(), "Delimiter", b"\n")
    with ModbusFrameGenerator(framer=kind, slave=1) as generator:
        assert generator.read_input_registers(0, count=2) == expected
        assert not generator.connected
        assert not generator.connect()
        assert not generator.is_socket_open()
        assert generator.send(expected) == len(expected)
        assert not generator.send(b"")
        assert generator.recv(256) == b""
        input_request = PDUreadInputRegisters(True, 7, address=0, count=2)
        assert generator.build_request(input_request) == expected
        assert input_request.dev_id == 7
    result = ModbusFrameGenerator(framer=kind, slave=22).parse_response(response)
    assert result.dev_id == 1
    assert result.registers == [10, 11]


def test_invalid_rtu_response():
    """Reject truncated data and frames with invalid checksums."""
    generator = ModbusFrameGenerator()
    for response in (b"", b"\x01\x04", bytes.fromhex("010304000a000b9b00")):
        with pytest.raises(ValueError, match="Failed to decode response"):
            generator.parse_response(response)


def test_offline_framer_types():
    """Reject network framers on the serial generator."""
    with pytest.raises(TypeError, match="Only RTU/ASCII"):
        ModbusFrameGenerator(framer=FramerType.SOCKET)


def test_configured_ascii_delimiter(monkeypatch):
    """Use the same configured delimiter as the serial framer."""
    monkeypatch.setattr(ModbusControlBlock(), "Delimiter", b"=")
    generator = ModbusFrameGenerator(framer=FramerType.ASCII, slave=1)
    assert generator.read_input_registers(0, count=2) == b":010400000002F9\r="
    assert generator.parse_response(b":010304000A000BE3\r=").registers == [10, 11]


def test_exception_response():
    """Keep the responding address and Modbus exception code."""
    response = ModbusFrameGenerator().parse_response(bytes.fromhex("01840b02c7"))
    assert response.dev_id == 1
    assert response.function_code == 0x84
    assert cast(PDUexception, response).exception_code == 0x0B


def test_custom_response():
    """Decode a response with the registered class."""

    class CustomResponse(PDUreadHoldingRegisters):
        """Custom decoder for function code 3."""

    generator = ModbusFrameGenerator()
    generator.register(CustomResponse)
    response = generator.parse_response(bytes.fromhex("010304000a000b9bf6"))
    assert isinstance(response, CustomResponse)
    assert response.registers == [10, 11]


def test_frame_generator_example(capsys):
    """Exercise the example with known Modbus frames."""
    run_frame_generator()
    output = capsys.readouterr().out
    assert "Frame: 01030064000285d4" in output
    assert "registers=[10, 11]" in output
