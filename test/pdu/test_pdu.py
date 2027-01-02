"""Test pdu."""

from copy import copy
from typing import Any
from unittest import mock

import pytest

from pymodbus import ExcCodes, ModbusIOException
from pymodbus.pdu import (
    DefinePDU,
    ModbusControlBlock,
    ModbusPdu,
    PDUexception,
    PDUgetClearModbusPlus,
    PDUreadCoils,
    PDUreadDeviceInformation,
    pack_bitstring,
    pdu_data,
    pdu_other,
    unpack_bitstring,
)


class TestPdu_alone:
    """Test modbus PDU."""

    @pytest.mark.parametrize(
        "is_request",
        [True, False],
    )
    @pytest.mark.parametrize(
        ("dev_id", "tid", "result"),
        [
            (0, 0, True),
            (-1, 0, False),
            (0, -1, False),
            (300, 0, False),
            (0, 66000, False),
        ],
    )
    def test_pdu_init(self, is_request, dev_id, tid, result):
        """Test ModbusPdu init."""
        if result:
            ModbusPdu(is_request, dev_id, tid)
        else:
            with pytest.raises(ModbusIOException):
                ModbusPdu(is_request, dev_id, tid)

    async def test_pdu_methods(self):
        """Test ModbusPdu methods."""
        pdu = ModbusPdu(True, 1, 117)
        assert not pdu.isError()
        x_str = str(pdu)
        for x in (
            ModbusPdu.__name__,
            "dev_id=1,",
            "function_code=-1,",
            "transaction_id=117",
        ):
            assert x in x_str
        assert pdu.decode_sub_function_code(b"") == -1
        assert pdu.calculatePduSize(True, b"") == 2
        pdu.function_code = 7
        assert pdu.preamble() == b"\x01\x07"
        pdu.from_bytes(b"\x09\x05")
        assert not pdu.to_bytes()
        assert pdu.dev_id == 9
        assert pdu.function_code == 5  # type: ignore[comparison-overlap]
        x = await pdu.build_response(
            mock.AsyncMock(return_value=[0]), mock.AsyncMock(return_value=0)
        )
        assert isinstance(x, PDUexception)
        assert x.dev_id == 9
        assert x.function_code == 5 | 0x80
        assert x.exception_code == ExcCodes.DEVICE_BUSY

    async def test_PDUexception(self):
        """Ensure that PDUexception is correct."""
        pdu = PDUexception(2, 0x01, 0x02)
        assert pdu.dev_id == 2
        assert pdu.function_code == 0x81
        assert pdu.exception_code == ExcCodes.ILLEGAL_ADDRESS
        assert pdu.isError()
        assert not pdu.calculatePduSize(True, b"\x00\x81")
        assert pdu.to_bytes() == b"\x02\x81\x02"
        assert not pdu.from_bytes(b"\x03\x84\x04")
        assert pdu.dev_id == 2
        assert pdu.function_code == 0x84
        assert pdu.exception_code == ExcCodes.DEVICE_FAILURE
        assert pdu.calculatePduSize(True, b"\x01\x81\x05") == 3
        x = await pdu.build_response(
            mock.AsyncMock(return_value=[0]), mock.AsyncMock(return_value=0)
        )
        assert isinstance(x, PDUexception)
        assert x.exception_code == ExcCodes.DEVICE_FAILURE
        x_str = str(pdu)
        for x in ("PDUexception", "dev_id", "function_code", "transaction_id"):
            assert x in x_str

    async def test_mask_write_register_store(self):
        """Test mask write register stores the masked value (spec 6.16 example)."""
        pdu = pdu_data.PDUmaskWriteRegister(
            True, 1, address=1, and_mask=0xF2, or_mask=0x25
        )
        pdu.control = ModbusControlBlock()
        v_get = mock.AsyncMock(return_value=[0x12])
        v_set = mock.AsyncMock(return_value=0)
        assert pdu == await pdu.build_response(v_get, v_set)
        v_set.assert_awaited_once_with(1, 0x16, 1, [0x17])

    async def test_read_write_registers_bad_read_address(self):
        """Test FC23 writes nothing when the read range is invalid (spec 6.17)."""
        pdu = pdu_data.PDUreadWriteMultipleRegisters(
            True, 1, address=100, count=2, write_address=0, registers=[7, 8]
        )
        pdu.control = ModbusControlBlock()
        v_get = mock.AsyncMock(return_value=ExcCodes.ILLEGAL_ADDRESS)
        v_set = mock.AsyncMock(return_value=None)
        response = await pdu.build_response(v_get, v_set)
        assert isinstance(response, PDUexception)
        assert response.exception_code == ExcCodes.ILLEGAL_ADDRESS
        v_set.assert_not_awaited()

    async def test_read_write_registers_read_fails_after_write(self):
        """Test FC23 returns the error of the read that follows the write."""
        pdu = pdu_data.PDUreadWriteMultipleRegisters(
            True, 1, address=0, count=2, write_address=0, registers=[7, 8]
        )
        pdu.control = ModbusControlBlock()
        v_get = mock.AsyncMock(side_effect=[[0, 0], ExcCodes.DEVICE_FAILURE])
        v_set = mock.AsyncMock(return_value=None)
        response = await pdu.build_response(v_get, v_set)
        assert isinstance(response, PDUexception)
        assert response.exception_code == ExcCodes.DEVICE_FAILURE
        v_set.assert_awaited_once_with(1, 0x17, 0, [7, 8])

    @pytest.mark.parametrize(
        ("msg", "result"),
        [
            (b"\x09\x82\x01", PDUexception),
            (b"\x09\x01\x03", PDUreadCoils),
            (b"\x01\x2b\x0e\x01\x02", PDUreadDeviceInformation),
            (b"\x09\x79\x01", None),
            (b"\x09\x79", None),
            (b"\x09", None),
            (b"\x08\x00\xf0\xf0\x00", None),
        ],
    )
    def test_decoder_lookup(self, msg, result):
        """Test decoder."""
        if result:
            assert DefinePDU.lookupPduClass(msg) == result
        else:
            assert not DefinePDU.lookupPduClass(msg)

    @pytest.mark.parametrize("is_request", [True, False])
    def test_decoder_methods(self, is_request):
        """Test decoder."""
        msg = b"\x01\x01\x00\x75\x00\x03" if is_request else b"\x01\x01\x01\x03"
        pdu_class = DefinePDU.lookupPduClass(msg)
        assert pdu_class
        assert len(msg) == pdu_class.calculatePduSize(is_request, msg)
        assert pdu_class.calculatePduSize(is_request, b"\x01\x79") == 0
        assert pdu_class.calculatePduSize(is_request, b"\x01\x01\x01") == 0
        assert pdu_class.calculatePduSize(is_request, b"\x01\x01\x01") == 0
        assert pdu_class.calculatePduSize(is_request, b"\x01\x81") == 0

    @pytest.mark.parametrize(
        ("pdu", "is_request", "frame"),
        [
            (pdu_data.PDUreadHoldingRegisters, False, b"\x01\x03\x01\xff"),
            (pdu_data.PDUreadInputRegisters, False, b"\x01\x04\x01\xff"),
            (
                pdu_data.PDUwriteMultipleRegisters,
                True,
                b"\x01\x10\x00\x00\x00\x02\x03\x00\x01\x00",
            ),
            (
                pdu_data.PDUreadWriteMultipleRegisters,
                False,
                b"\x01\x17\x03\x00\x01\x00",
            ),
            (pdu_other.PDUgetCommEventLog, False, b"\x01\x0c\x05\x00\x00\x00\x00\x00"),
            (
                pdu_other.PDUreadFileRecord,
                True,
                b"\x01\x14\x08\x06\x00\x01\x00\x02\x00\x03\x00",
            ),
            (pdu_other.PDUreadFileRecord, False, b"\x01\x14\x03\x03\x06\x00"),
            (pdu_other.PDUreadFileRecord, False, b"\x01\x14\x03\x05\x06\x00"),
            (pdu_other.PDUwriteFileRecord, True, b"\x01\x15\x05\x06\x00\x01\x00\x02"),
            (
                pdu_other.PDUwriteFileRecord,
                True,
                b"\x01\x15\x07\x06\x00\x01\x00\x02\x00\x01",
            ),
        ],
    )
    def test_from_bytes_bad_byte_count(self, pdu, is_request, frame):
        """Test from_bytes returns an error text, and never raises, on a bad byte count."""
        assert pdu(is_request, 1).from_bytes(frame)

    @pytest.mark.parametrize(
        ("pdu", "kwargs"),
        [
            (pdu_data.PDUwriteSingleRegister, {"address": 0, "registers": [65536]}),
            (pdu_data.PDUwriteSingleRegister, {"address": 0, "registers": [-1]}),
            (
                pdu_data.PDUwriteMultipleRegisters,
                {"address": 0, "registers": [1, 70000]},
            ),
            (pdu_data.PDUwriteMultipleRegisters, {"address": 0, "registers": [-1, 1]}),
            (
                pdu_data.PDUreadWriteMultipleRegisters,
                {"address": 0, "count": 1, "write_address": 0, "registers": [70000]},
            ),
        ],
    )
    def test_to_bytes_register_out_of_range(self, pdu, kwargs):
        """Test to_bytes raises ModbusIOException, not struct.error, on a register outside 0..65535."""
        with pytest.raises(ModbusIOException):
            pdu(True, 1, **kwargs).to_bytes()

    @pytest.mark.parametrize(
        ("pdu", "is_request", "frame"),
        [
            (pdu_data.PDUreadCoils, False, b"\x01\x01\x01\x01"),
            (pdu_data.PDUreadDiscreteInputs, False, b"\x01\x02\x01\x01"),
            (pdu_data.PDUreadHoldingRegisters, False, b"\x01\x03\x02\x00\x01"),
            (pdu_data.PDUreadInputRegisters, False, b"\x01\x04\x02\x00\x01"),
            (pdu_data.PDUreadWriteMultipleRegisters, False, b"\x01\x17\x02\x00\x01"),
            (
                pdu_other.PDUgetCommEventLog,
                False,
                b"\x01\x0c\x06\x00\x00\x00\x00\x00\x00",
            ),
            (pdu_other.PDUreportDeviceId, False, b"\x01\x11\x01\xff"),
            (pdu_other.PDUreadFifoQueue, False, b"\x01\x18\x00\x02\x00\x00"),
        ],
    )
    def test_calculate_pdu_size_minimum(self, pdu, is_request, frame):
        """Test the shortest valid frame is complete, and anything shorter is not."""
        assert pdu.calculatePduSize(is_request, frame) == len(frame)
        for length in range(len(frame)):
            assert not pdu.calculatePduSize(is_request, frame[:length])

    @pytest.mark.parametrize(
        ("pdu", "is_request", "frame"),
        [
            (pdu_data.PDUreadCoils, False, b"\x01\x01\x00"),
            (pdu_data.PDUreadHoldingRegisters, False, b"\x01\x03\x00"),
            (pdu_data.PDUreadHoldingRegisters, False, b"\x01\x03\x01\xff"),
            (pdu_data.PDUreadWriteMultipleRegisters, False, b"\x01\x17\x00"),
            (pdu_other.PDUgetCommEventLog, False, b"\x01\x0c\x03\x00\x00\x00"),
            (pdu_other.PDUreportDeviceId, False, b"\x01\x11\x00"),
            (pdu_other.PDUreadFifoQueue, False, b"\x01\x18\x00\x00"),
            (pdu_other.PDUreadFifoQueue, False, b"\x01\x18\x00\x01\x00"),
            (PDUgetClearModbusPlus, False, b"\x01\x08\x00\x15\x00\x03\x00\x04"),
        ],
    )
    def test_calculate_pdu_size_below_minimum(self, pdu, is_request, frame):
        """Test a frame shorter than the minimum PDU is not reported as complete."""
        assert not pdu.calculatePduSize(is_request, frame)

    @pytest.mark.parametrize(
        ("is_server", "frame", "text"),
        [
            (True, b"\x01\x08\x00\x00\x7b\x00", "message=b'{\\x00'"),
            (False, b"\x01\x08\x00\x00\x7d\x7b", "message=b'}{'"),
            (
                False,
                b"\x01\x2b\x0e\x01\x01\x00\x00\x01\x00\x02AB",
                "information={0: b'AB'}",
            ),
            (
                True,
                b"\x01\x15\x0c\x06\x00\x01\x00\x02\x00\x01\x7b\x7d\x06\x00\x01",
                "record_data=b'{}'",
            ),
        ],
    )
    def test_decoder_debug_log_braces(self, is_server, frame, text):
        """Test decode logs a PDU with braces in its text at debug level."""
        pdu_class = DefinePDU.lookupPduClass(frame)
        assert pdu_class
        pdu = pdu_class(is_server, 1)
        pdu.from_bytes(frame)
        assert text in str(pdu)

    @pytest.mark.parametrize(
        ("pdu", "text"),
        [
            (
                PDUexception(1, 3, ExcCodes.ILLEGAL_ADDRESS, transaction_id=7),
                "PDUexception-response (dev_id=1, function_code=131, transaction_id=7), "
                "exception_code=2",
            ),
            (
                pdu_data.PDUreadHoldingRegisters(
                    False, 1, 7, address=5, registers=[17, 18]
                ),
                "PDUreadHoldingRegisters-response (dev_id=1, function_code=3, "
                "transaction_id=7), address=5, count=2, registers=[17, 18]",
            ),
            (
                pdu_data.PDUreadWriteMultipleRegisters(
                    True, 1, 7, address=5, count=2, write_address=9, registers=[17]
                ),
                "PDUreadWriteMultipleRegisters-request (dev_id=1, function_code=23, "
                "transaction_id=7), address=5, count=2, registers=[17], write_address=9",
            ),
            (
                PDUreadDeviceInformation(True, 1, 7, read_code=2, object_id=3),
                "PDUreadDeviceInformation-request (dev_id=1, function_code=43, "
                "transaction_id=7), read_code=2, object_id=3, information={}, "
                "conformity=131, next_object_id=0, more_follows=0",
            ),
        ],
    )
    def test_str(self, pdu, text):
        """Test the text of a PDU, as shown in the debug log."""
        assert str(pdu) == text

    @pytest.mark.parametrize("pack", ["pack", "pack8", "unpack"])
    @pytest.mark.parametrize(
        ("pack_run", "bytestream", "bitlist", "padding"),
        [
            (  # 0
                1,
                b"\x01",
                [True],
                7,
            ),
            (  # 1
                1,
                b"\x05",
                [True, False, True],
                5,
            ),
            (  # 2
                2,
                b"\x01\x00",
                [True] + [False] * 15,
                0,
            ),
            (  # 3
                2,
                b"\x01\x00",
                [True],
                15,
            ),
            (  # 4
                3,
                b"\x00\x80",
                [False] * 15 + [True],
                0,
            ),
            (  # 5
                3,
                b"\x00\x01",
                [False] * 8 + [True] + [False] * 7,
                0,
            ),
            (  # 6
                3,
                b"\x01\x80",
                [True] + [False] * 14 + [True],
                0,
            ),
            (  # 7
                3,
                b"\x00\x05",
                [False] * 8 + [True, False, True] + [False] * 5,
                0,
            ),
            (  # 8
                3,
                b"\x01\x05",
                [True] + [False] * 7 + [True, False, True] + [False] * 5,
                0,
            ),
            (  # 9
                3,
                b"\x81\x05",
                [True] + [False] * 6 + [True, True, False, True] + [False] * 5,
                0,
            ),
            (  # 10
                3,
                b"\x00\x01\x81\x05",
                [False] * 8
                + [True]
                + [False] * 7
                + [True]
                + [False] * 6
                + [True, True, False, True]
                + [False] * 5,
                0,
            ),
            (  # 11
                3,
                b"\x00\x01",
                [False] * 8 + [True],
                7,
            ),
            (  # 12
                3,
                b"\x00\x05",
                [False] * 8 + [True, False, True],
                5,
            ),
            (  # 13
                3,
                b"\x01\x05",
                [True] + [False] * 7 + [True, False, True],
                5,
            ),
            (  # 14
                3,
                b"\x81\x05",
                [True] + [False] * 6 + [True, True, False, True],
                5,
            ),
            (  # 15
                3,
                b"\x00\x01\x81\x05",
                [False] * 8
                + [True]
                + [False] * 7
                + [True]
                + [False] * 6
                + [True, True, False, True],
                5,
            ),
        ],
    )
    def test_bit_packing(self, pack, bytestream, pack_run, bitlist, padding):
        """Test all string <=> bit packing functions."""
        original = copy(bitlist)
        match pack:
            case "pack":
                if pack_run in (2, 3):
                    assert pack_bitstring(bitlist, align_byte=False) == bytestream
            case "pack8":
                if pack_run in (1, 3):
                    original = copy(bitlist)
                    assert pack_bitstring(bitlist, align_byte=True) == bytestream
                    assert original == bitlist
            case "unpack":
                original_b = copy(bytestream)
                assert unpack_bitstring(bytestream) == bitlist + [False] * padding
                assert original_b == bytestream
            case _:  # pragma: no cover
                raise TypeError("Test case not handled!")
        assert original == bitlist

    def test_bit_packing_all_bytes(self):
        """Test every byte value, in both directions."""
        for value in range(256):
            bits = [bool(value >> bit & 1) for bit in range(8)]
            assert unpack_bitstring(bytes([value])) == bits
            assert pack_bitstring(bits) == bytes([value])

    @pytest.mark.parametrize("align_byte", [True, False])
    def test_bit_packing_empty(self, align_byte):
        """Test no bits."""
        assert pack_bitstring([], align_byte=align_byte) == b""
        assert unpack_bitstring(b"") == []

    @pytest.mark.parametrize("count", [1, 7, 8, 9, 16, 17, 1968, 2000])
    def test_bit_packing_padding(self, count):
        """Test the unused bits are 0, also when the last bits are False."""
        for last in (True, False):
            bits = [True] * (count - 1) + [last]
            for align_byte, size in ((True, 8), (False, 16)):
                result = pack_bitstring(bits, align_byte=align_byte)
                padding = [False] * (-count % size)
                assert unpack_bitstring(result) == bits + padding

    def test_bit_packing_truthy(self):
        """Test values which are not bool, in another sequence than a list."""
        bits: Any = (2, 0, "x", None)
        assert pack_bitstring(bits) == b"\x05"

    def test_bit_unpacking_new_list(self):
        """Test changing the result does not influence the next result."""
        bits = unpack_bitstring(b"\x01")
        bits[0] = False
        assert unpack_bitstring(b"\x01\x01") == ([True] + [False] * 7) * 2

    def test_pdu_register_as_byte(self):
        """Test verify functions."""
        registers = [int.from_bytes(b"ab", "big"), int.from_bytes(b"cd", "big")]
        # NOT ALLOWED, NO conversion.
        req = pdu_data.PDUreadHoldingRegisters(
            False, 0, address=117, registers=registers, count=3
        )
        assert len(req.registers) == 2
        assert req.registers[0] == 24930
        assert req.registers[1] == 25444

    @pytest.mark.parametrize(
        ("pdu", "request_params", "frame", "result"),
        [
            (pdu_data.PDUreadCoils, {"address": 1, "count": 5}, b"\x01\x01\x1f", True),
            (pdu_data.PDUreadCoils, {"address": 1, "count": 8}, b"\x01\x01\xff", True),
            (pdu_data.PDUreadCoils, {"address": 1, "count": 9}, b"\x01\x01\xff", False),
            (
                pdu_data.PDUreadHoldingRegisters,
                {"address": 1, "count": 1},
                b"\x03\x02\x00\x01",
                True,
            ),
            (
                pdu_data.PDUreadHoldingRegisters,
                {"address": 1, "count": 2},
                b"\x03\x02\x00\x01",
                False,
            ),
            (
                pdu_data.PDUwriteSingleCoil,
                {"address": 1, "bits": [True]},
                b"\x05\x00\x01\xff\x00",
                True,
            ),
            (
                pdu_data.PDUwriteSingleCoil,
                {"address": 2, "bits": [True]},
                b"\x05\x00\x01\xff\x00",
                False,
            ),
            (
                pdu_data.PDUwriteMultipleRegisters,
                {"address": 1, "registers": [1, 2]},
                b"\x10\x00\x01\x00\x02",
                True,
            ),
            (
                pdu_data.PDUwriteMultipleRegisters,
                {"address": 2, "registers": [1, 2]},
                b"\x10\x00\x01\x00\x02",
                False,
            ),
            (
                pdu_data.PDUreadWriteMultipleRegisters,
                {"address": 1, "count": 1, "write_address": 5, "registers": [1, 2]},
                b"\x17\x02\x00\x01",
                True,
            ),
        ],
    )
    def test_is_response_to(self, pdu, request_params, frame, result):
        """Test that a response is compared with the request."""
        data = b"\x01" + frame
        response_class = DefinePDU.lookupPduClass(data)
        assert response_class
        response = response_class(False, 1)
        assert not response.from_bytes(data)
        request = pdu(True, 1, **request_params)
        assert response.is_response_to(request) is result
        exception = PDUexception(1, pdu.function_code, ExcCodes.DEVICE_BUSY)
        assert exception.is_response_to(request)


class TestPdus:
    """Test modbus PDU."""

    @pytest.mark.parametrize(
        "cases",
        ["id", "params"],
    )
    async def test_init(self, cases, paramPDU):
        """Ensure that __init__ runs correctly."""
        pdu, _api, params, _msg, params2, _msg = paramPDU
        match cases:
            case "id":
                with pytest.raises(TypeError):
                    pdu()
                with pytest.raises(TypeError):
                    pdu(True)
                assert pdu(False, 0)
                assert pdu(True, 1)
                with pytest.raises(ModbusIOException):
                    pdu(True, -1)
                with pytest.raises(ModbusIOException):
                    pdu(True, 256)
            case "params":
                assert pdu(False, 1, **params)
                assert pdu(False, 1, **params2)
                assert pdu(False, 1, **(params | params2))
                dev_id = 63
                params_comb = params | {
                    "transaction_id": 9112,
                }
                pdu_obj = pdu(True, dev_id, **params_comb)
                assert pdu_obj
                assert str(pdu_obj)
                assert 0 < pdu.function_code < 0x80
                for key, value in params_comb.items():
                    assert getattr(pdu_obj, key) == value
            case _:  # pragma: no cover
                raise TypeError("Test case not handled!")

    @pytest.mark.parametrize(
        "cases",
        ["isError", "sub_func", "store", "str"],
    )
    async def test_methods(self, cases, paramPDU):
        """Ensure that __init__ runs correctly."""
        pdu, _api, params, msg, _params2, _msg = paramPDU
        match cases:
            case "isError":
                assert not pdu(False, 0).isError()
            case "sub_func":
                x = pdu(False, 0)
                x_fc = x.sub_function_code
                assert x_fc == x.decode_sub_function_code(msg)
            case "store":
                x = pdu(False, 0, **params)
                x.control = ModbusControlBlock()
                v_get = mock.AsyncMock(return_value=[0])
                v_set = mock.AsyncMock(return_value=0)
                assert await x.build_response(v_get, v_set)
                if v_set.called:
                    v_set.return_value = ExcCodes.DEVICE_FAILURE
                    assert isinstance(
                        await x.build_response(v_get, v_set), PDUexception
                    )
                if v_get.called:
                    v_set.return_value = 0
                    v_get.return_value = ExcCodes.DEVICE_FAILURE
                    assert isinstance(
                        await x.build_response(v_get, v_set), PDUexception
                    )

            case "str":
                x_str = str(pdu(False, 0, **params))
                assert x_str.startswith(
                    f"{pdu.__name__}-response (dev_id=0, "
                    f"function_code={pdu.function_code}, transaction_id=0), "
                )
                for key in params:
                    assert x_str.count(f", {key}=") == 1
            case _:  # pragma: no cover
                raise TypeError("Test case not handled!")

    @pytest.mark.parametrize("is_request", [True, False])
    def test_to_bytes(self, is_request, paramPDU):
        """Ensure that __init__ runs correctly."""
        if is_request:
            pdu, _api, params, msg, params2, _msg = paramPDU
        else:
            pdu, _api, params2, _msg, params, msg = paramPDU
        params_comb = params2 | params
        x = pdu(is_request, 1, **params)
        assert msg == x.to_bytes()
        x = pdu(is_request, 1, **params_comb)
        assert msg == x.to_bytes()
        if hasattr(x, "verify"):
            with (
                mock.patch.object(x, "verify", mock.MagicMock(return_value="test")),
                pytest.raises(ModbusIOException),
            ):
                x.to_bytes()

    @pytest.mark.parametrize("is_request", [True, False])
    def test_from_bytes(self, is_request, paramPDU):
        """Ensure that __init__ runs correctly."""
        if is_request:
            pdu, _api, params, msg, _params2, _msg = paramPDU
        else:
            pdu, _api, _params2, _msg, params, msg = paramPDU
        result = pdu(is_request, 1, **params)
        x = pdu(is_request, 1)
        x.from_bytes(msg)
        if "bits" in params:
            for entry in (result, x):
                if j := len(entry.bits) % 8:
                    entry.bits += [False] * (8 - j)
                    entry.count = len(result.bits)
        for key in params:
            assert getattr(result, key) == getattr(x, key)
        result_str = str(result)
        x_str = str(x)
        for entry in params:
            assert entry in result_str
            assert entry in x_str
        if hasattr(x, "verify"):
            with mock.patch.object(x, "verify", mock.MagicMock(return_value="test")):
                assert x.from_bytes(msg) == "test"

    @pytest.mark.parametrize("is_request", [True, False])
    def test_calc_etc(self, is_request, paramPDU):
        """Ensure that __init__ runs correctly."""
        if is_request:
            pdu, _api, _params, msg, _params2, _msg = paramPDU
        else:
            pdu, _api, _params2, _msg, _params, msg = paramPDU
        x = pdu(is_request, 1)
        assert len(msg) == pdu.calculatePduSize(is_request, msg)
        if not hasattr(x, "verify"):
            return
        x.from_bytes(msg)
        if is_request and hasattr(x, "address"):
            org_addr = x.address
            for address in -1, 65535 + 1:
                x.address = address
                assert isinstance(x.verify(), str)
            x.address = org_addr
            assert not x.verify()
        if hasattr(x, "count"):
            org_count = x.count
            for count in -1, x.MAX_COUNT + 1:
                x.count = count
                assert isinstance(x.verify(), str)
            x.count = org_count
        assert not x.verify()
        assert not pdu.calculatePduSize(is_request, msg[:2])
        assert not pdu.calculatePduSize(is_request, msg[:-1])

    def test_decoder_lookup(self, paramPDU):
        """Test decoder."""
        pdu, _api, _params, msg, _params2, _msg = paramPDU
        result = DefinePDU.lookupPduClass(msg)
        assert result == pdu

    async def test_roundtrip(self, paramPDU):
        """Ensure that __init__ runs correctly."""
        pdu_class, _api, _params, msg_req, params2, _msg = paramPDU

        # Build client, issuing req.
        pdu = pdu_class(True, 1)
        assert not pdu.from_bytes(msg_req)
        assert pdu.to_bytes() == msg_req

        # Build server, responding to req.
        pdu = pdu_class(True, 1)
        pdu.control = ModbusControlBlock()
        pdu.control.identity.MajorMinorRevision = "1.0"
        assert not pdu.from_bytes(msg_req)
        if "bits" in params2:
            v_get = mock.AsyncMock(return_value=[True])
        elif "registers" in params2 or "and_mask" in params2:
            v_get = mock.AsyncMock(return_value=[1])
        else:
            v_get = mock.AsyncMock(return_value=0)
        assert pdu == await pdu.build_response(v_get, mock.AsyncMock(return_value=0))
        assert not pdu.is_request
        msg_resp = pdu.to_bytes()
        assert msg_resp

        # Client, check response
        pdu = pdu_class(False, 1)
        assert not pdu.from_bytes(msg_resp)
        assert pdu.to_bytes() == msg_resp
