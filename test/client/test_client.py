"""Test client sync."""

import asyncio
import socket
import ssl
from typing import cast
from unittest import mock

import pytest

import pymodbus.client as lib_client
from examples.helper import generate_ssl, get_certificate
from pymodbus import (
    FramerType,
    ModbusControlBlock,
    ModbusException,
    ModbusIOException,
    ModbusPdu,
)
from pymodbus.client import ModbusBaseClient
from pymodbus.client.mixin import ModbusClientMixin
from pymodbus.pdu import pdu_data, pdu_diag, pdu_other
from pymodbus.transport.transport import CommParams, CommType


BASE_PORT = 6500


class TestMixin:
    """Test mixin for clients."""

    @pytest.mark.parametrize(
        ("word_order", "registers"),
        [
            ("big", (0xFFFF, 0xFFFE, 1, 2)),
            ("little", (0xFFFE, 0xFFFF, 2, 1)),
        ],
    )
    def test_convert_from_registers_several_values(self, word_order, registers):
        """Test that value order and signs are kept when several values are converted."""
        convert = ModbusClientMixin.convert_from_registers
        datatype = ModbusClientMixin.DATATYPE.INT32
        assert convert(registers, datatype, word_order) == [-2, 65538]
        assert convert((), datatype, word_order) == []
        with pytest.raises(OverflowError):
            convert([0, 1, 2, 65536], datatype, word_order)

    @pytest.mark.parametrize(
        "arglist",
        [
            [
                {},
                {"address": 0x01},
                {"address": 0x01, "value": False},
                {"msg": b"long message"},
                {"toggle": False},
                {"address": 0x01, "values": [False, True]},
                {"address": 0x01, "values": [22, 44]},
                {"records": (0, 0)},
            ]
        ],
    )
    @pytest.mark.parametrize(
        ("method", "arg", "pdu_request"),
        [
            ("read_coils", 1, pdu_data.PDUreadCoils),
            ("read_discrete_inputs", 1, pdu_data.PDUreadDiscreteInputs),
            ("read_holding_registers", 1, pdu_data.PDUreadHoldingRegisters),
            ("read_input_registers", 1, pdu_data.PDUreadInputRegisters),
            ("write_coil", 2, pdu_data.PDUwriteSingleCoil),
            ("write_register", 2, pdu_data.PDUwriteSingleRegister),
            ("read_exception_status", 0, pdu_other.PDUreadExceptionStatus),
            ("diag_query_data", 3, pdu_diag.PDUreturnQueryData),
            (
                "diag_restart_communication",
                4,
                pdu_diag.PDUrestartCommunicationsOption,
            ),
            (
                "diag_read_diagnostic_register",
                0,
                pdu_diag.PDUreturnDiagnosticRegister,
            ),
            (
                "diag_change_ascii_input_delimeter",
                0,
                pdu_diag.PDUchangeAsciiInputDelimiter,
            ),
            ("diag_force_listen_only", 0, pdu_diag.PDUforceListenOnlyMode),
            ("diag_clear_counters", 0, pdu_diag.PDUclearCounters),
            ("diag_read_bus_message_count", 0, pdu_diag.PDUreturnBusMessageCount),
            (
                "diag_read_bus_comm_error_count",
                0,
                pdu_diag.PDUreturnBusCommunicationErrorCount,
            ),
            (
                "diag_read_bus_exception_error_count",
                0,
                pdu_diag.PDUreturnBusExceptionErrorCount,
            ),
            (
                "diag_read_device_message_count",
                0,
                pdu_diag.PDUreturnDeviceMessageCount,
            ),
            (
                "diag_read_device_no_response_count",
                0,
                pdu_diag.PDUreturnDeviceNoResponseCount,
            ),
            ("diag_read_device_nak_count", 0, pdu_diag.PDUreturnDeviceNAKCount),
            ("diag_read_device_busy_count", 0, pdu_diag.PDUreturnDeviceBusyCount),
            (
                "diag_read_bus_char_overrun_count",
                0,
                pdu_diag.PDUreturnDeviceBusCharacterOverrunCount,
            ),
            ("diag_read_iop_overrun_count", 0, pdu_diag.PDUreturnIopOverrunCount),
            ("diag_clear_overrun_counter", 0, pdu_diag.PDUclearOverrunCount),
            ("diag_getclear_modbus_response", 0, pdu_diag.PDUgetClearModbusPlus),
            (
                "diag_get_comm_event_counter",
                0,
                pdu_other.PDUgetCommEventCounter,
            ),
            ("diag_get_comm_event_log", 0, pdu_other.PDUgetCommEventLog),
            ("write_coils", 5, pdu_data.PDUwriteMultipleCoils),
            ("write_registers", 6, pdu_data.PDUwriteMultipleRegisters),
            ("readwrite_registers", 0, pdu_data.PDUreadWriteMultipleRegisters),
            ("readwrite_registers", 6, pdu_data.PDUreadWriteMultipleRegisters),
            ("mask_write_register", 1, pdu_data.PDUmaskWriteRegister),
            ("report_device_id", 0, pdu_other.PDUreportDeviceId),
            ("read_file_record", 7, pdu_other.PDUreadFileRecord),
            ("write_file_record", 7, pdu_other.PDUwriteFileRecord),
            ("read_fifo_queue", 1, pdu_other.PDUreadFifoQueue),
            ("read_device_information", 0, pdu_diag.PDUreadDeviceInformation),
        ],
    )
    def test_client_mixin(self, arglist, method, arg, pdu_request):
        """Test mixin responses."""
        pdu_to_call = None

        def fake_execute(_self, _no_response_expected, request):
            """Set PDU request."""
            nonlocal pdu_to_call
            pdu_to_call = request

        with mock.patch.object(ModbusClientMixin, "execute", fake_execute):
            getattr(ModbusClientMixin(), method)(**arglist[arg])
            assert isinstance(pdu_to_call, pdu_request)

    def test_client_mixin_write_sequence(self):
        """Write methods must accept any Sequence of values, e.g. a tuple (#2957)."""
        requests: list[ModbusPdu] = []

        def fake_execute(_self, _no_response_expected, request):
            """Collect PDU requests."""
            requests.append(request)

        with mock.patch.object(ModbusClientMixin, "execute", fake_execute):
            client = ModbusClientMixin()
            client.write_coils(1, [True, False, True])
            client.write_coils(1, (True, False, True))
            client.write_registers(1, [22, 44])
            client.write_registers(1, (22, 44))
            client.readwrite_registers(address=1, read_count=2, values=[22, 44])
            client.readwrite_registers(address=1, read_count=2, values=(22, 44))
        encoded = [request.to_bytes() for request in requests]
        assert len(encoded) == 6
        assert encoded[1::2] == encoded[0::2]

    def test_client_mixin_ascii_delimiter(self):
        """Delimiter char goes in the high byte of the data field (spec 6.8, sub function 03)."""
        requests: list[ModbusPdu] = []

        def fake_execute(_self, _no_response_expected, request):
            """Collect PDU requests."""
            requests.append(request)

        with mock.patch.object(ModbusClientMixin, "execute", fake_execute):
            ModbusClientMixin().diag_change_ascii_input_delimeter()
            ModbusClientMixin().diag_change_ascii_input_delimeter(delimiter=0x41)
        assert requests[0].to_bytes() == b"\x01\x08\x00\x03\x0a\x00"
        assert requests[1].to_bytes() == b"\x01\x08\x00\x03\x41\x00"
        control = ModbusControlBlock()
        requests[1].from_bytes(requests[1].to_bytes())
        requests[1].control = control
        asyncio.run(requests[1].build_response(None, None))
        assert control.delimiter == b"A"

    @pytest.mark.parametrize(("word_order"), ["big", "little", None])
    @pytest.mark.parametrize(
        ("datatype", "value", "registers", "string_encoding"),
        [
            (
                ModbusClientMixin.DATATYPE.STRING,
                "abcdÇ",
                [0x6162, 0x6364, 0xC387],
                "utf-8",
            ),
            (
                ModbusClientMixin.DATATYPE.STRING,
                "abcdÇ",
                [0x6162, 0x6364, 0xC387],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.STRING,
                "abcdÇ",
                [0x6162, 0x6364, 0x8000],
                "cp437",
            ),
            (
                ModbusClientMixin.DATATYPE.STRING,
                "abc",
                [0x6100, 0x6200, 0x6300],
                "utf-16-le",
            ),
            (
                ModbusClientMixin.DATATYPE.STRING,
                "abc",
                [0x0061, 0x0062, 0x0063],
                "utf-16-be",
            ),
            (ModbusClientMixin.DATATYPE.STRING, "a", [0x6100], None),
            (ModbusClientMixin.DATATYPE.UINT16, 27123, [0x69F3], None),
            (ModbusClientMixin.DATATYPE.INT16, -27123, [0x960D], None),
            (ModbusClientMixin.DATATYPE.INT16, [-27123, 27123], [0x960D, 0x69F3], None),
            (ModbusClientMixin.DATATYPE.UINT32, 27123, [0x0000, 0x69F3], None),
            (ModbusClientMixin.DATATYPE.UINT32, 32145678, [0x01EA, 0x810E], None),
            (
                ModbusClientMixin.DATATYPE.UINT32,
                [27123, 32145678],
                [0x0000, 0x69F3, 0x01EA, 0x810E],
                None,
            ),
            (ModbusClientMixin.DATATYPE.INT32, -32145678, [0xFE15, 0x7EF2], None),
            (
                ModbusClientMixin.DATATYPE.INT32,
                [32145678, -32145678],
                [0x01EA, 0x810E, 0xFE15, 0x7EF2],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.UINT64,
                1234567890123456789,
                [0x1122, 0x10F4, 0x7DE9, 0x8115],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.INT64,
                -1234567890123456789,
                [0xEEDD, 0xEF0B, 0x8216, 0x7EEB],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.INT64,
                [1234567890123456789, -1234567890123456789],
                [0x1122, 0x10F4, 0x7DE9, 0x8115, 0xEEDD, 0xEF0B, 0x8216, 0x7EEB],
                None,
            ),
            (ModbusClientMixin.DATATYPE.FLOAT32, 27123.5, [0x46D3, 0xE700], None),
            (ModbusClientMixin.DATATYPE.FLOAT32, 3.141592, [0x4049, 0x0FD8], None),
            (ModbusClientMixin.DATATYPE.FLOAT32, -3.141592, [0xC049, 0x0FD8], None),
            (
                ModbusClientMixin.DATATYPE.FLOAT32,
                [27123.5, 3.141592, -3.141592],
                [0x46D3, 0xE700, 0x4049, 0x0FD8, 0xC049, 0x0FD8],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.FLOAT64,
                27123.5,
                [0x40DA, 0x7CE0, 0x0000, 0x0000],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.FLOAT64,
                3.14159265358979,
                [0x4009, 0x21FB, 0x5444, 0x2D11],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.FLOAT64,
                -3.14159265358979,
                [0xC009, 0x21FB, 0x5444, 0x2D11],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.FLOAT64,
                [3.14159265358979, -3.14159265358979],
                [0x4009, 0x21FB, 0x5444, 0x2D11, 0xC009, 0x21FB, 0x5444, 0x2D11],
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [True],
                [256],  # 0x01 0x00
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [True] + [False] * 15,
                [256],  # 0x01 0x00
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [False] * 8 + [True] + [False] * 7,
                [1],  # 0x00 0x01
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [False] * 15 + [True],
                [128],  # 0x00 0x80
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [True] + [False] * 14 + [True],
                [384],  # 0x01 0x80
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [False] * 8 + [True, False, True] + [False] * 5,
                [5],  # 0x00 0x05
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [True] + [False] * 7 + [True, False, True] + [False] * 5,
                [261],  # 0x01 0x05
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [True] + [False] * 6 + [True, True, False, True] + [False] * 5,
                [33029],  # 0x81 0x05
                None,
            ),
            (
                ModbusClientMixin.DATATYPE.BITS,
                [False] * 8
                + [True]
                + [False] * 7
                + [True]
                + [False] * 6
                + [True, True, False, True]
                + [False] * 5,
                [1, 33029],  # 92340480 = 0x00 0x01 0x81 0x05
                None,
            ),
        ],
    )
    def test_client_mixin_convert(
        self, datatype, word_order, registers, value, string_encoding
    ):
        """Test converter methods."""
        if word_order == "little":
            if not (datatype_len := datatype.value[1]):
                registers = list(reversed(registers))
            else:
                reversed_regs: list[int] = []
                for x in range(0, len(registers), datatype_len):
                    single_value_regs = registers[x : x + datatype_len]
                    single_value_regs.reverse()
                    reversed_regs = reversed_regs + single_value_regs
                registers = reversed_regs

        kwargs = {
            **({"word_order": word_order} if word_order else {}),
            **({"string_encoding": string_encoding} if string_encoding else {}),
        }

        regs = ModbusClientMixin.convert_to_registers(value, datatype, **kwargs)
        assert regs == registers
        result = ModbusClientMixin.convert_from_registers(registers, datatype, **kwargs)
        # if datatype == ModbusClientMixin.DATATYPE.BITS:
        #    if missing := len(value) % 16:
        #        value += [False] * (16 - missing)
        if datatype == ModbusClientMixin.DATATYPE.FLOAT32:
            if isinstance(result, list):
                result = [round(v, 6) for v in result]
            else:
                result = round(cast(float, result), 6)
        elif datatype == ModbusClientMixin.DATATYPE.BITS and (
            missing := len(value) % 16
        ):
            x_value = value + [False] * (16 - missing)
            assert result == x_value
            return
        assert result == value

    def test_client_mixin_convert_unsupported_encoding(self):
        """Test an unknown string encoding raises TypeError."""
        datatype = ModbusClientMixin.DATATYPE.STRING
        with pytest.raises(TypeError, match="no-such-encoding"):
            ModbusClientMixin.convert_to_registers(
                "abcd", datatype, string_encoding="no-such-encoding"
            )
        with pytest.raises(TypeError, match="no-such-encoding"):
            ModbusClientMixin.convert_from_registers(
                [0x6162, 0x6364], datatype, string_encoding="no-such-encoding"
            )

    @pytest.mark.parametrize(
        ("datatype", "value", "registers"),
        [
            (ModbusClientMixin.DATATYPE.STRING, "0123", [b"\x30\x31", b"\x32\x33"]),
            (ModbusClientMixin.DATATYPE.UINT16, 258, [b"\x01\x02"]),
            (ModbusClientMixin.DATATYPE.INT16, -32510, [b"\x81\x02"]),
            (
                ModbusClientMixin.DATATYPE.INT16,
                [-32510, 258],
                [b"\x81\x02", b"\x01\x02"],
            ),
            (ModbusClientMixin.DATATYPE.UINT32, 16909060, [b"\x01\x02", b"\x03\x04"]),
            (ModbusClientMixin.DATATYPE.INT32, -2130574588, [b"\x81\x02", b"\x03\x04"]),
            (
                ModbusClientMixin.DATATYPE.UINT64,
                72623859790382856,
                [b"\x01\x02", b"\x03\x04", b"\x05\x06", b"\x07\x08"],
            ),
            (
                ModbusClientMixin.DATATYPE.INT64,
                -9150748177064392952,
                [b"\x81\x02", b"\x03\x04", b"\x05\x06", b"\x07\x08"],
            ),
            (ModbusClientMixin.DATATYPE.FLOAT32, 8.125736, [b"\x41\x02", b"\x03\x04"]),
            (
                ModbusClientMixin.DATATYPE.FLOAT64,
                147552.502453,
                [b"\x41\x02", b"\x03\x04", b"\x05\x06", b"\x14\x16"],
            ),
        ],
    )
    def test_client_mixin_convert_1234(self, datatype, registers, value):
        """Test converter methods."""
        for i in range(0, len(registers)):
            registers[i] = int.from_bytes(registers[i], "big")
        regs = ModbusClientMixin.convert_to_registers(value, datatype)
        result = ModbusClientMixin.convert_from_registers(regs, datatype)
        if (
            datatype == ModbusClientMixin.DATATYPE.FLOAT32
            or datatype == ModbusClientMixin.DATATYPE.FLOAT64
        ):
            result = round(cast(float, result), 6)
        assert result == value
        assert regs == registers

    @pytest.mark.parametrize("word_order", ["big", "little"])
    @pytest.mark.parametrize(
        ("datatype", "value"),
        [
            (ModbusClientMixin.DATATYPE.STRING, "Hello"),
            (ModbusClientMixin.DATATYPE.STRING, "abcdefghij"),
            (ModbusClientMixin.DATATYPE.BITS, [True, False, True] + [False] * 17),
            (ModbusClientMixin.DATATYPE.INT32, 123456),
            (ModbusClientMixin.DATATYPE.INT32, [1, 2, 3, 4]),
        ],
    )
    def test_client_mixin_convert_from_registers_no_mutation(
        self, datatype, value, word_order
    ):
        """convert_from_registers must not mutate input and stay deterministic."""
        registers = ModbusClientMixin.convert_to_registers(
            value, datatype, word_order=word_order
        )
        snapshot = list(registers)
        first = ModbusClientMixin.convert_from_registers(
            registers, datatype, word_order=word_order
        )
        assert registers == snapshot
        second = ModbusClientMixin.convert_from_registers(
            registers, datatype, word_order=word_order
        )
        assert first == second

    @pytest.mark.parametrize("word_order", ["big", "little"])
    @pytest.mark.parametrize(
        ("datatype", "value"),
        [
            (ModbusClientMixin.DATATYPE.UINT16, 258),
            (ModbusClientMixin.DATATYPE.INT32, -2130574588),
            (ModbusClientMixin.DATATYPE.UINT64, 72623859790382856),
            (ModbusClientMixin.DATATYPE.FLOAT32, 8.125736),
            (ModbusClientMixin.DATATYPE.STRING, "abcdef"),
        ],
    )
    def test_client_mixin_convert_from_registers_sequence(
        self, datatype, value, word_order
    ):
        """convert_from_registers must accept any Sequence[int], e.g. a tuple (#2957)."""
        registers = ModbusClientMixin.convert_to_registers(
            value, datatype, word_order=word_order
        )
        from_list = ModbusClientMixin.convert_from_registers(
            registers, datatype, word_order=word_order
        )
        from_tuple = ModbusClientMixin.convert_from_registers(
            tuple(registers), datatype, word_order=word_order
        )
        assert from_tuple == from_list

    def test_client_mixin_convert_fail(self):
        """Test convert fail."""
        with pytest.raises(TypeError):
            ModbusClientMixin.convert_to_registers(
                123, ModbusClientMixin.DATATYPE.STRING
            )

        with pytest.raises(ModbusException):
            ModbusClientMixin.convert_from_registers(
                [123], ModbusClientMixin.DATATYPE.FLOAT64
            )

        with pytest.raises(TypeError):
            ModbusClientMixin.convert_to_registers(
                bool,  # type: ignore[arg-type]
                ModbusClientMixin.DATATYPE.BITS,
            )

    @pytest.mark.parametrize(
        ("datatype", "value"),
        [
            (ModbusClientMixin.DATATYPE.INT16, "1"),
            (ModbusClientMixin.DATATYPE.INT16, 1.5),
            (ModbusClientMixin.DATATYPE.UINT16, -1),
            (ModbusClientMixin.DATATYPE.UINT16, 65536),
            (ModbusClientMixin.DATATYPE.INT32, None),
            (ModbusClientMixin.DATATYPE.UINT32, [1, "2"]),
            (ModbusClientMixin.DATATYPE.INT64, (1, 2)),
            (ModbusClientMixin.DATATYPE.UINT64, 2**64),
            (ModbusClientMixin.DATATYPE.FLOAT32, "1.5"),
            (ModbusClientMixin.DATATYPE.FLOAT32, 1e39),
            (ModbusClientMixin.DATATYPE.FLOAT64, [1.5, None]),
        ],
    )
    def test_client_mixin_convert_value_fail(self, datatype, value):
        """Test a value that does not match the data type."""
        with pytest.raises(TypeError, match=f"does not match {datatype.name}"):
            ModbusClientMixin.convert_to_registers(value, datatype)

    @pytest.mark.parametrize("word_order", ["Little", "little-endian", "middle", None])
    def test_client_mixin_convert_word_order_fail(self, word_order):
        """Test an unknown word_order is rejected instead of treated as big."""
        with pytest.raises(TypeError, match="word_order"):
            ModbusClientMixin.convert_to_registers(
                0x01020304,
                ModbusClientMixin.DATATYPE.UINT32,
                word_order=word_order,  # type: ignore[arg-type]
            )
        with pytest.raises(TypeError, match="word_order"):
            ModbusClientMixin.convert_from_registers(
                [0x0102, 0x0304],
                ModbusClientMixin.DATATYPE.UINT32,
                word_order=word_order,  # type: ignore[arg-type]
            )

    def test_client_mixin_convert_datatype_fail(self):
        """Test convert fail."""
        with pytest.raises(TypeError):
            ModbusClientMixin.convert_to_registers(123, ("s", 0))  # type: ignore[arg-type]

        with pytest.raises(TypeError):
            ModbusClientMixin.convert_from_registers([123], ("d", 4))  # type: ignore[arg-type]

    def test_client_mixin_execute(self):
        """Test mixin execute."""
        a = ModbusClientMixin()
        a.execute(False, cast(ModbusPdu, None))


class TestClientBase:
    """Test client code."""

    @pytest.mark.parametrize(
        "arg_list",
        [
            {
                "fix": {
                    "opt_args": {
                        "timeout": 3 + 2,
                        "retries": 3 + 2,
                        "reconnect_delay": 117,
                        "reconnect_delay_max": 250,
                    },
                    "defaults": {
                        "timeout": 3,
                        "retries": 3,
                        "reconnect_delay": 100,
                        "reconnect_delay_max": 1000 * 60 * 5,
                    },
                },
                "serial": {
                    "pos_arg": "/dev/tty",
                    "opt_args": {
                        "framer": FramerType.ASCII,
                        "baudrate": 19200 + 500,
                        "bytesize": 8 - 1,
                        "parity": "E",
                        "stopbits": 1 + 1,
                        "handle_local_echo": True,
                    },
                    "defaults": {
                        "port": "/dev/tty",
                        "framer": FramerType.RTU,
                        "baudrate": 19200,
                        "bytesize": 8,
                        "parity": "N",
                        "stopbits": 1,
                        "handle_local_echo": False,
                    },
                },
                "tcp": {
                    "pos_arg": "192.168.1.2",
                    "opt_args": {
                        "port": 112,
                        "framer": FramerType.ASCII,
                        "source_address": ("195.6.7.8", 1025),
                    },
                    "defaults": {
                        "port": 502,
                        "framer": FramerType.SOCKET,
                        "source_address": None,
                    },
                },
                "tls": {
                    "pos_arg": "192.168.1.2",
                    "opt_args": {
                        "port": 802,
                        "framer": FramerType.SOCKET,
                        "source_address": None,
                        "sslctx": None,
                    },
                    "defaults": {
                        "port": 802,
                        "framer": FramerType.SOCKET,
                        "source_address": None,
                        "sslctx": None,
                    },
                },
                "udp": {
                    "pos_arg": "192.168.1.2",
                    "opt_args": {
                        "port": 121,
                        "framer": FramerType.ASCII,
                        "source_address": ("195.6.7.8", 1025),
                    },
                    "defaults": {
                        "port": 502,
                        "framer": FramerType.SOCKET,
                        "source_address": None,
                    },
                },
            },
        ],
    )
    @pytest.mark.parametrize(
        ("type_args", "clientclass"),
        [
            # TBD ("serial", lib_client.AsyncModbusSerialClient),
            # TBD ("serial", lib_client.ModbusSerialClient),
            ("tcp", lib_client.AsyncModbusTcpClient),
            ("tcp", lib_client.ModbusTcpClient),
            ("tls", lib_client.AsyncModbusTlsClient),
            ("tls", lib_client.ModbusTlsClient),
            ("udp", lib_client.AsyncModbusUdpClient),
            ("udp", lib_client.ModbusUdpClient),
        ],
    )
    @pytest.mark.parametrize("test_default", [True, False])
    async def test_client_instanciate(
        self,
        arg_list,
        type_args,
        clientclass,
        test_default,
    ):
        """Try to instantiate clients."""
        cur_args = arg_list[type_args]
        if test_default:
            client = clientclass(cur_args["pos_arg"])
        else:
            client = clientclass(
                cur_args["pos_arg"],
                **arg_list["fix"]["opt_args"],
                **cur_args["opt_args"],
            )

        # a successful execute
        client.transaction = mock.Mock(**{"execute.return_value": True})

        # a unsuccessful connect
        client.connect = lambda: False
        client.transport = None
        pdu = pdu_data.PDUreadCoils(True, 1, address=1, count=1)
        with pytest.raises(ModbusException):
            client.execute(False, pdu)

    async def test_client_modbusbaseclient(self):
        """Test modbus base client class."""
        client = ModbusBaseClient(
            FramerType.ASCII,
            3,
            CommParams(
                host="localhost",
                port=BASE_PORT + 1,
                comm_type=CommType.TCP,
            ),
            None,
            None,
            None,
        )
        assert str(client)
        client.set_max_no_responses(110)
        client.close()

    @pytest.mark.parametrize(
        ("aborted", "max_count", "expect"),
        [(0, 0, 2), (0, 1, 3), (0, 7, 9), (2, 3, 3), (2, 0, 1)],
    )
    async def test_client_set_max_no_responses(self, aborted, max_count, expect):
        """Test new limit is used at once, and requests already aborted still count."""
        client = lib_client.AsyncModbusTcpClient("127.0.0.1", retries=0, timeout=0.001)
        client.ctx.connection_made(mock.AsyncMock())
        client.ctx.low_level_send = mock.Mock()
        client.ctx.connection_lost = mock.Mock()  # type: ignore[method-assign]
        for _ in range(aborted):
            with pytest.raises(ModbusIOException):
                await client.read_coils(117, count=5)
        client.set_max_no_responses(max_count)
        requests = 0
        while not client.ctx.connection_lost.called and requests <= expect:
            requests += 1
            with pytest.raises(ModbusIOException):
                await client.read_coils(117, count=5)
        assert requests == expect

    async def test_client_connection_made(self):
        """Test protocol made connection."""
        client = lib_client.AsyncModbusTcpClient("127.0.0.1")
        assert not client.connected

        transport = mock.AsyncMock()
        transport.close = lambda: ()
        client.ctx.connection_made(transport)
        rc = client.connected
        client.close()
        assert rc

    async def test_client_base_async(self):
        """Test modbus base client class."""
        async with ModbusBaseClient(
            FramerType.ASCII,
            3,
            CommParams(
                host="localhost",
                port=BASE_PORT + 2,
                comm_type=CommType.TCP,
            ),
            None,
            None,
            None,
        ) as client:
            str(client)
            client.ctx = mock.Mock()
            client.ctx.connect = mock.AsyncMock(return_value=True)
            assert await client.connect()
            client.ctx.close = mock.Mock()
            client.close()

    async def test_client_protocol(self):
        """Test protocol made connection."""
        client = lib_client.AsyncModbusTcpClient("127.0.0.1")
        client.ctx.loop = mock.Mock()
        client.ctx.callback_connected()
        client.ctx.callback_disconnected(None)
        client = lib_client.AsyncModbusTcpClient(
            "127.0.0.1", trace_connect=client.ctx.dummy_trace_connect
        )
        client.ctx.loop = mock.Mock()
        client.ctx.callback_connected()
        client.ctx.callback_disconnected(None)
        assert str(client.ctx)

    async def test_client_async_execute(self):
        """Test modbus base client class."""
        async with ModbusBaseClient(
            FramerType.ASCII,
            3,
            CommParams(
                host="localhost",
                port=BASE_PORT + 2,
                comm_type=CommType.TCP,
            ),
            None,
            None,
            None,
        ) as client:
            str(client)
            client.ctx = mock.Mock()
            client.ctx.execute = mock.AsyncMock(return_value="response")
            assert await client.execute(False, None)

    async def test_client_udp_source_address(self):
        """Test the async udp client binds to source_address."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as free:
            free.bind(("127.0.0.1", 0))
            source_address = free.getsockname()
        client = lib_client.AsyncModbusUdpClient(
            "127.0.0.1", port=BASE_PORT + 3, source_address=source_address
        )
        assert await client.connect()
        assert client.ctx.transport.get_extra_info("sockname") == source_address
        client.close()

    @mock.patch.object(lib_client.ModbusUdpClient, "_run_async", False)
    def test_client_udp_connect(self):
        """Test the Udp client connection method."""
        with mock.patch.object(socket, "socket") as mock_method:

            class DummySocket:
                """Dummy socket."""

                fileno = 1

                def settimeout(self, *a, **kwa):
                    """Set timeout."""

                def setblocking(self, _flag):
                    """Set blocking."""

            mock_method.return_value = DummySocket()
            client = lib_client.ModbusUdpClient("127.0.0.1")
            assert client.connect()

        with mock.patch.object(socket, "socket") as mock_method:
            mock_method.side_effect = OSError()
            client = lib_client.ModbusUdpClient("127.0.0.1")
            assert not client.connect()

    @mock.patch.object(lib_client.ModbusTcpClient, "_run_async", False)
    def test_client_tcp_connect(self):
        """Test the tcp client connection method."""
        with mock.patch.object(socket, "create_connection") as mock_method:
            _socket = mock.MagicMock()
            mock_method.return_value = _socket
            client = lib_client.ModbusTcpClient("127.0.0.1")
            _socket.getsockname.return_value = ("dmmy", 1234)
            assert client.connect()

        with mock.patch.object(socket, "create_connection") as mock_method:
            mock_method.side_effect = OSError()
            client = lib_client.ModbusTcpClient("127.0.0.1")
            assert not client.connect()

    @mock.patch.object(lib_client.ModbusTcpClient, "_run_async", False)
    def test_client_tcp_reuse(self):
        """Test the tcp client connection method."""
        with mock.patch.object(socket, "create_connection") as mock_method:
            _socket = mock.MagicMock()
            mock_method.return_value = _socket
            client = lib_client.ModbusTcpClient("127.0.0.1")
            _socket.getsockname.return_value = ("dmmy", 1234)
            assert client.connect()
        client.close()
        with mock.patch.object(socket, "create_connection") as mock_method:
            _socket = mock.MagicMock()
            mock_method.return_value = _socket
            client = lib_client.ModbusTcpClient("127.0.0.1")
            _socket.getsockname.return_value = ("dmmy", 1234)
            assert client.connect()
        client.close()

    @pytest.mark.parametrize("use_async", [True, False])
    def test_client_tls_connect(self, use_async):
        """Test the tls client connection method."""
        if use_async:
            sslctx = generate_ssl(
                False,
                certfile=get_certificate("crt"),
                keyfile=get_certificate("key"),
            )
        else:
            sslctx = generate_ssl(
                False,
                certfile=get_certificate("crt"),
                keyfile=get_certificate("key"),
            )
        with mock.patch.object(ssl.SSLSocket, "connect") as mock_method:
            client = lib_client.ModbusTlsClient(
                "127.0.0.1",
                sslctx=sslctx,
            )
            assert client.connect()

        with mock.patch.object(socket, "create_connection") as mock_method:
            mock_method.side_effect = OSError()
            client = lib_client.ModbusTlsClient("127.0.0.1", sslctx=sslctx)
            assert not client.connect()

    def test_client_tls_connect2(self):
        """Test the tls client connection method."""
        sslctx = generate_ssl(
            False,
            certfile=get_certificate("crt"),
            keyfile=get_certificate("key"),
        )
        with mock.patch.object(ssl.SSLSocket, "connect") as mock_method:
            client = lib_client.ModbusTlsClient(
                "127.0.0.1", sslctx=sslctx, source_address=("0.0.0.0", 0)
            )
            assert client.connect()

        with mock.patch.object(socket, "create_connection") as mock_method:
            mock_method.side_effect = OSError()
            client = lib_client.ModbusTlsClient("127.0.0.1", sslctx=sslctx)
            assert not client.connect()

    def test_client_tls_connect_check_hostname(self):
        """Test the tls client gives the host to a sslctx that checks the hostname."""
        sslctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        assert sslctx.check_hostname
        with mock.patch.object(ssl.SSLSocket, "connect"):
            client = lib_client.ModbusTlsClient("127.0.0.1", sslctx=sslctx)
            assert client.connect()
        assert isinstance(client.socket, ssl.SSLSocket)
        assert client.socket.server_hostname == "127.0.0.1"
        client.close()

    def test_sync_block(self):
        """Test sync block."""
        with lib_client.ModbusTcpClient("127.0.0.1") as client:
            assert not client.connected

    def test_sync_execute(self):
        """Test sync execute."""
        client = lib_client.ModbusTcpClient("127.0.0.1")
        client.connect = mock.Mock(return_value=False)  # type: ignore[method-assign]
        with pytest.raises(ModbusException):
            client.execute(False, None)  # type: ignore[arg-type]
        client.transaction = mock.Mock()
        client.connect.return_value = True
        client.execute(False, None)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        ("client_class"),
        [
            lib_client.AsyncModbusSerialClient,
            lib_client.AsyncModbusTcpClient,
            lib_client.AsyncModbusTlsClient,
            lib_client.AsyncModbusUdpClient,
            lib_client.ModbusSerialClient,
            lib_client.ModbusTcpClient,
            lib_client.ModbusTlsClient,
            lib_client.ModbusUdpClient,
        ],
    )
    async def test_wrong_framer(self, client_class):
        """Check use of wrong framer."""
        with pytest.raises(TypeError):
            client_class("host", framer="dummy")

    async def test_instance_serial(self):
        """Test instantiate."""
        _client = lib_client.AsyncModbusSerialClient("port")
