"""Test exceptions."""

import pytest

from pymodbus import ModbusException, ModbusIOException


class TestExceptions:  # pylint: disable=too-few-public-methods
    """Unittest for the pymodbus.exceptions module."""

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
