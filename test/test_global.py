"""Test datastore."""

import contextlib
import logging
import os
import struct
from unittest import mock

import pytest

from pymodbus import (
    Log,
    ModbusException,
    ModbusIOException,
    pymodbus_apply_logging_config,
)
from pymodbus.logging import pymodbus_get_last_frames
from pymodbus.utilities import hexlify_packets


class TestGlobal:
    """Tests of pymodbus logging."""

    LOG_FILE = "pymodbus.log"

    @classmethod
    def teardown_class(cls):
        """Remove test file."""
        if "CI" not in os.environ:  # pragma: no cover
            with contextlib.suppress(FileNotFoundError):
                os.remove(cls.LOG_FILE)

    def test_log_dont_call_build_msg(self):
        """Verify that build_msg is not called unnecessary."""
        with mock.patch("pymodbus.logging.Log.build_msg") as build_msg_mock:
            Log.setLevel(logging.INFO)
            Log.debug("test")
            build_msg_mock.assert_not_called()

            Log.setLevel(logging.DEBUG)
            Log.debug("test2")
            build_msg_mock.assert_called_once()

    def test_log_simple(self):
        """Test simple string."""
        txt = "simple string"
        log_txt = Log.build_msg(txt)
        assert log_txt == txt

    @pytest.mark.parametrize(
        ("txt", "result", "params"),
        [
            ("string {} {} {}", "string 101 102 103", (101, 102, 103)),
            ("string {}", "string 0x41 0x42 0x43 0x44", (b"ABCD", ":hex")),
            ("string {}", "string 41424344", (b"ABCD", ":b2a")),
            ("string {}", "string 125", (125, ":str")),
            ("string {} {}", "string 0 ", (0, "")),
        ],
    )
    def test_log_parms(self, txt, result, params):
        """Test string with parameters (old f-string)."""
        log_txt = Log.build_msg(txt, *params)
        assert log_txt == result

    def test_apply_logging(self):
        """Test pymodbus_apply_logging_config."""
        pymodbus_apply_logging_config("debug", self.LOG_FILE)
        pymodbus_apply_logging_config("info")
        pymodbus_apply_logging_config(logging.NOTSET)
        Log.debug("test 1no")
        pymodbus_apply_logging_config(logging.CRITICAL)
        Log.debug("test 1no")
        pymodbus_apply_logging_config("debug")
        Log.debug("test 1")
        Log.debug("test 1")
        Log.debug("test 1")
        Log.error("get frames")
        Log.critical("get frames")
        pymodbus_apply_logging_config(logging.CRITICAL)
        Log.warning("test 2no")
        pymodbus_apply_logging_config("warning")
        Log.warning("test 2")
        Log.warning("test 2")
        Log.warning("test 2")
        pymodbus_apply_logging_config(logging.CRITICAL)
        Log.critical("test 3no")
        pymodbus_apply_logging_config("critical")
        Log.critical("test 3")
        Log.critical("test 3")
        Log.critical("test 3")
        pymodbus_apply_logging_config(logging.CRITICAL)
        Log.error("test 4no")
        pymodbus_apply_logging_config("error")
        Log.error("test 4")
        Log.error("test 4")
        Log.error("test 4")
        pymodbus_apply_logging_config(logging.CRITICAL)
        Log.info("test 5no")
        pymodbus_apply_logging_config("info")
        Log.info("test 5")
        Log.info("test 5")
        Log.info("test 5")
        logging.shutdown()

    def test_apply_build_no(self):
        """Test pymodbus_apply_logging_config."""
        with mock.patch("pymodbus.logging.Log.build_msg") as build:
            build.return_value = None
            Log.critical("test 0")
            pymodbus_apply_logging_config("debug")
            Log.debug("test 1")
            pymodbus_apply_logging_config("warning")
            Log.warning("test 2")
            pymodbus_apply_logging_config("critical")
            pymodbus_apply_logging_config("error")
            Log.error("test 4")
            pymodbus_apply_logging_config("info")
            Log.info("test 5")

    def test_log_get_frames(self):
        """Test get_frames."""
        pymodbus_get_last_frames()
        for _ in range(100):
            Log.transport_dump(Log.SEND_DATA, b"678", b"9")
        pymodbus_get_last_frames()

    def test_log_repeat(self):
        """Test repeating log Frames."""
        text = "msg being repeated."
        assert text == Log.build_msg(text)
        assert Log.build_msg(text) == "Repeating...."
        assert not Log.build_msg(text)

    def test_transport_dump(self):
        """Test transport_dump."""
        pymodbus_apply_logging_config("error")
        Log.transport_dump(Log.SEND_DATA, b"123", b"4")
        for _ in range(100):
            Log.transport_dump(Log.SEND_DATA, b"678", b"9")
        pymodbus_apply_logging_config("debug")
        Log.transport_dump(Log.SEND_DATA, b"123", b"4")

    def test_get_frames_repeated(self):
        """Test equal messages in the dump give one repeat line."""
        Log.setLevel(logging.ERROR)
        pymodbus_get_last_frames()
        for _ in range(4):
            Log.transport_dump(Log.SEND_DATA, b"\x01\x03", b"")
        assert pymodbus_get_last_frames() == (
            "\n>>>>> send: 0x1 0x3\n>>>>> Repeating...."
        )

    def test_transport_dump_repeated(self):
        """Test equal messages never log None."""
        Log.setLevel(logging.DEBUG)
        with mock.patch.object(Log._logger, "debug") as debug:  # pylint: disable=protected-access
            for _ in range(4):
                Log.transport_dump(Log.SEND_DATA, b"\x02\x04", b"")
        messages = [call.args[0] for call in debug.call_args_list]
        assert messages == ["send: 0x2 0x4", "Repeating...."]

    def test_build_frame_log_line(self):
        """Test build_frame_log_line."""
        Log.build_frame_log_line(Log.SEND_DATA, b"123", b"4")
        Log.build_frame_log_line(Log.RECV_DATA, b"123", b"4")
        Log.build_frame_log_line("Unknown", b"123", b"4")

    def setup_method(self):
        """Initialize the test environment."""
        self.data = struct.pack(  # pylint: disable=attribute-defined-outside-init
            ">HHHH", 0x1234, 0x2345, 0x3456, 0x4567
        )
        self.string = (  # pylint: disable=attribute-defined-outside-init
            b"test the computation"
        )

    def teardown_method(self):
        """Clean up the test environment."""

    def test_hexlify_packets(self):
        """Test hexlify_packets."""
        assert hexlify_packets(b"123") == "0x31 0x32 0x33"
        assert not hexlify_packets(None)

    exceptions = [
        ModbusException("bad base"),
        ModbusIOException("bad register"),
        ModbusException("bad connection"),
    ]

    def test_exceptions(self):
        """Test all module exceptions."""
        for exc in self.exceptions:
            with pytest.raises(ModbusException, match="Modbus Error:"):
                raise exc

    @pytest.mark.parametrize(
        ("exc", "text"),
        [
            (ModbusException("bad base"), "bad base"),
            (ModbusIOException("bad register"), "[Input/Output] bad register"),
            (ModbusException("bad connection"), "bad connection"),
        ],
    )
    def test_exception_text(self, exc, text):
        """Test the text of each exception, including its category."""
        assert exc.string == text
        assert exc.args == (text,)
        assert str(exc) == f"Modbus Error: {text}"

    def test_io_exception_message(self):
        """Test ModbusIOException keeps its message attribute."""
        assert (
            ModbusIOException("bad register").message == "[Input/Output] bad register"
        )

    def test_is_error(self):
        """Test is_error()."""
        assert self.exceptions[0].isError()
