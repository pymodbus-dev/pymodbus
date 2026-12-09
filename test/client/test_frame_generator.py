"""Test offline Modbus frame generation and decoding."""

from typing import cast

import pytest

from pymodbus.client import ModbusFrameGenerator
from pymodbus.framer import FramerType
from pymodbus.pdu import PDUexception
from pymodbus.pdu.data_message import PDUreadHoldingRegisters, PDUreadInputRegisters


class TestFrameGenerator:
    """Test trame generator."""

    def test_offline_calls(self):
        """Check read/write coils/registers and diagnostic."""
        with ModbusFrameGenerator(framer=FramerType.RTU, dev_id=1) as generator:
            assert not generator.connected
            assert not generator.is_socket_open()
            x = (bytes.fromhex("010100000002bdcb"), bytes.fromhex("010101031189"))
            assert generator.read_coils(0, count=2) == x
            x = (bytes.fromhex("010500000000cdca"), bytes.fromhex("01050000ff008c3a"))
            assert generator.write_coil(0, value=False) == x
            x = (bytes.fromhex("010300000002c40b"), bytes.fromhex("010304000100022a32"))
            assert generator.read_holding_registers(0, count=2) == x
            x = (bytes.fromhex("01060000007bc9e9"), bytes.fromhex("010600000001480a"))
            assert generator.write_register(0, value=123) == x

    @pytest.mark.parametrize(
        ("kind", "frame_req", "frame_resp"),
        [
            (
                FramerType.RTU,
                bytes.fromhex("01040000000271cb"),
                bytes.fromhex("010404000100022b85"),
            ),
            (FramerType.ASCII, b":010400000002F9\r\n", b":01040400010002F4\r\n"),
            (
                FramerType.SOCKET,
                bytes.fromhex("000000000006010400000002"),
                bytes.fromhex("00000000000701040400010002"),
            ),
        ],
    )
    def test_offline_framing(self, kind, frame_req, frame_resp):
        """Build a request and decode a frame received from a different unit."""
        with ModbusFrameGenerator(framer=kind, dev_id=1) as generator:
            assert generator.read_input_registers(0, count=2) == (frame_req, frame_resp)
            result = generator.parse_response(frame_resp)
            assert isinstance(result, PDUreadInputRegisters)
            result = generator.parse_request(frame_req)
            assert isinstance(result, PDUreadInputRegisters)

    def test_invalid_rtu_response(self):
        """Reject truncated data and frames with invalid checksums."""
        generator = ModbusFrameGenerator()
        for response in (b"", b"\x01\x04", bytes.fromhex("010304000a000b9b00")):
            with pytest.raises(ValueError, match="Failed to decode response"):
                generator.parse_response(response)

    def test_configured_ascii_delimiter(self):
        """Use the delimiter configured in the control block of the framer."""
        generator = ModbusFrameGenerator(framer=FramerType.ASCII, dev_id=1)
        generator.framer_client.control.Delimiter = b"="
        assert generator.read_input_registers(0, count=2)[0] == b":010400000002F9\r="
        assert generator.parse_response(b":010304000A000BE3\r=").registers == [10, 11]

    def test_exception_response(self):
        """Keep the responding address and Modbus exception code."""
        response = ModbusFrameGenerator().parse_response(bytes.fromhex("01840b02c7"))
        assert response.dev_id == 1
        assert response.function_code == 0x84
        assert cast(PDUexception, response).exception_code == 0x0B

    def test_custom_response(self):
        """Decode a response with the registered class."""

        class CustomResponse(PDUreadHoldingRegisters):
            """Custom decoder for function code 3."""

        generator = ModbusFrameGenerator()
        generator.register(CustomResponse)
        response = generator.parse_response(bytes.fromhex("010304000a000b9bf6"))
        assert isinstance(response, CustomResponse)
        assert response.registers == [10, 11]

    def test_errors(self):
        """Test keyerror."""
        with pytest.raises(TypeError):
            ModbusFrameGenerator(dev_id=500)
        with pytest.raises(TypeError):
            ModbusFrameGenerator(framer=cast(FramerType, "dummy"))
        generator = ModbusFrameGenerator()
        with pytest.raises(ValueError, match="Failed to decode request"):
            generator.parse_request(bytes.fromhex("010404000100002b85"))
