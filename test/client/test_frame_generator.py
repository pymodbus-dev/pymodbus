"""Test offline Modbus frame generation and decoding."""

from typing import cast

import pytest

from pymodbus import FramerType, ModbusFrameGenerator, PDUexception
from pymodbus.pdu import PDUreadInputRegisters
from pymodbus.pdu.pdu import FileRecord
from pymodbus.pdu.pdu_other import PDUreadFileRecord


class TestFrameGenerator:
    """Test trame generator."""

    def test_offline_calls(self):
        """Check read/write coils/registers and diagnostic."""
        with ModbusFrameGenerator(framer=FramerType.RTU, dev_id=1) as generator:
            assert not generator.connected
            assert not generator.is_socket_open()
            x = (bytes.fromhex("010100000002bdcb"), bytes.fromhex("010101031189"))
            assert generator.read_coils(0, count=2) == x
            x = (bytes.fromhex("010500000000cdca"), bytes.fromhex("010500000000cdca"))
            assert generator.write_coil(0, value=False) == x
            x = (bytes.fromhex("010300000002c40b"), bytes.fromhex("010304000100022a32"))
            assert generator.read_holding_registers(0, count=2) == x
            x = (bytes.fromhex("01060000007bc9e9"), bytes.fromhex("01060000007bc9e9"))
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
                bytes.fromhex("000100000006010400000002"),
                bytes.fromhex("00010000000701040400010002"),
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

    @pytest.mark.parametrize("kind", list(FramerType))
    @pytest.mark.parametrize(
        ("dev_id", "call_id", "expected"), [(5, 1, 5), (5, 7, 5), (0, 1, 1), (0, 7, 7)]
    )
    def test_dev_id(self, kind, dev_id, call_id, expected):
        """Use dev_id of the generator, or of the call when it is not set."""
        generator = ModbusFrameGenerator(framer=kind, dev_id=dev_id)
        frame_req, frame_resp = generator.read_coils(0, count=2, device_id=call_id)
        assert generator.parse_request(frame_req).dev_id == expected
        assert generator.parse_response(frame_resp).dev_id == expected

    @pytest.mark.parametrize(
        ("start_tid", "expected"), [(1, [1, 2, 3]), (65534, [65534, 65535, 1])]
    )
    def test_start_tid(self, start_tid, expected):
        """Count the transaction id from start_tid."""
        generator = ModbusFrameGenerator(framer=FramerType.SOCKET, start_tid=start_tid)
        for tid in expected:
            frame_req, frame_resp = generator.read_coils(0, count=2)
            assert generator.parse_request(frame_req).transaction_id == tid
            assert generator.parse_response(frame_resp).transaction_id == tid

    def test_pdu_transaction_id(self):
        """Keep a transaction id set in the PDU."""
        generator = ModbusFrameGenerator(framer=FramerType.SOCKET)
        pdu = PDUreadInputRegisters(True, 1, transaction_id=33, address=0, count=2)
        frame_req, frame_resp = generator.execute(False, pdu)
        assert generator.parse_request(frame_req).transaction_id == 33
        assert generator.parse_response(frame_resp).transaction_id == 33

    def test_invalid_rtu_response(self):
        """Reject truncated data and frames with invalid checksums."""
        generator = ModbusFrameGenerator()
        for response in (b"", b"\x01\x04", bytes.fromhex("010304000a000b9b00")):
            with pytest.raises(ValueError, match="Failed to decode response"):
                generator.parse_response(response)

    def test_configured_ascii_delimiter(self):
        """Use the delimiter configured in the control block of the framer."""
        generator = ModbusFrameGenerator(framer=FramerType.ASCII, dev_id=1)
        generator.framer_client.get_mcb(1).Delimiter = b"="
        assert generator.read_input_registers(0, count=2)[0] == b":010400000002F9\r="
        assert generator.parse_response(b":010304000A000BE3\r=").registers == [10, 11]

    def test_exception_response(self):
        """Keep the responding address and Modbus exception code."""
        response = ModbusFrameGenerator().parse_response(bytes.fromhex("01840b02c7"))
        assert response.dev_id == 1
        assert response.function_code == 0x84
        assert cast(PDUexception, response).exception_code == 0x0B

    def test_errors(self):
        """Test keyerror."""
        with pytest.raises(TypeError):
            ModbusFrameGenerator(dev_id=500)
        with pytest.raises(TypeError):
            ModbusFrameGenerator(start_tid=65536)
        with pytest.raises(TypeError):
            ModbusFrameGenerator(framer=cast(FramerType, "dummy"))
        generator = ModbusFrameGenerator()
        with pytest.raises(ValueError, match="Failed to decode request"):
            generator.parse_request(bytes.fromhex("010404000100002b85"))

    @pytest.mark.parametrize("kind", list(FramerType))
    def test_single_write_echo(self, kind):
        """The response to a single write echoes the request."""
        generator = ModbusFrameGenerator(framer=kind, dev_id=1)
        for value in (False, True):
            frame = generator.write_coil(3, value)[1]
            assert generator.parse_response(frame).bits[0] is value
        frame = generator.write_register(3, 1234)[1]
        assert generator.parse_response(frame).registers == [1234]

    @pytest.mark.parametrize("kind", list(FramerType))
    def test_read_file_record(self, kind):
        """The simulated response carries the requested number of registers."""
        generator = ModbusFrameGenerator(framer=kind, dev_id=1)
        records = [FileRecord(file_number=1, record_number=2, record_length=4)]
        frame = generator.read_file_record(records)[1]
        response = cast(PDUreadFileRecord, generator.parse_response(frame))
        assert [r.record_data for r in response.records] == [bytes(4)]
        assert records[0].record_data == b""
