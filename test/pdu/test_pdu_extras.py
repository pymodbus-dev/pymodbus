"""Singular tests."""

from unittest import mock

import pytest

from pymodbus import DefinePDU, ModbusException, ModbusIOException
from pymodbus.constants import CLEAR_STATISTICS, DeviceInformation, ExcCodes
from pymodbus.pdu import (
    FileRecord,
    ModbusControlBlock,
    PDUexception,
    pdu_data,
    pdu_diag,
    pdu_other,
)
from pymodbus.pdu.device import RemoteReceiveEvent


class TestPDUExtras:
    """Modbus PDU singular tests."""

    @pytest.mark.parametrize(
        "frame",
        [
            b"\x00\x0f\x00\x01\x00\x10\x01\xff",
            b"\x00\x0f\x00\x01\x00\x08\x02\xff\x00",
            b"\x00\x0f\x00\x01\x00\x08\x01",
            b"\x00\x0f\x00\x01\x00\x08\x01\xff\x00",
        ],
    )
    async def test_bit_1(self, frame):
        """Test write multiple coils rejects inconsistent byte counts."""
        request = pdu_data.PDUwriteMultipleCoils(True, 0)
        request.control = ModbusControlBlock()
        assert request.from_bytes(frame)
        mx = mock.AsyncMock(return_value=ExcCodes.ILLEGAL_VALUE)
        result = await request.build_response(mx, mx)
        assert isinstance(result, PDUexception)
        assert result.exception_code == ExcCodes.ILLEGAL_VALUE

    def test_write_coils_default_count(self):
        """Test write multiple coils calculates count when omitted."""
        pdu = pdu_data.PDUwriteMultipleCoils(True, 0, address=1, bits=[True, False])
        assert pdu.count == 2
        assert pdu.to_bytes() == b"\x00\x0f\x00\x01\x00\x02\x01\x01"

    @pytest.mark.parametrize(
        ("count", "bits"),
        [
            (8, []),
            (16, [True]),
            (1, [True, True]),
        ],
    )
    def test_write_coils_count_mismatch(self, count, bits):
        """Test write multiple coils rejects mismatched bits and count."""
        pdu = pdu_data.PDUwriteMultipleCoils(True, 0, address=1, count=count, bits=bits)
        with pytest.raises(ModbusIOException, match="Invalid bits"):
            pdu.to_bytes()

    @pytest.mark.parametrize(("count", "byte"), [(3, 0xFF), (10, 0xFF), (8, 0xFF)])
    async def test_write_coils_padding(self, count, byte):
        """Write multiple coils only forces the requested quantity of outputs."""
        nbytes = (count + 7) // 8
        frame = (
            b"\x00\x0f\x00\x00"
            + count.to_bytes(2, "big")
            + bytes([nbytes])
            + bytes([byte]) * nbytes
        )
        request = pdu_data.PDUwriteMultipleCoils(True, 0)
        request.control = ModbusControlBlock()
        assert request.from_bytes(frame) is None
        assert len(request.bits) == count
        set_mock = mock.AsyncMock(return_value=0)
        get_mock = mock.AsyncMock(return_value=[True] * count)
        await request.build_response(get_mock, set_mock)
        assert set_mock.call_args.args[3] == [True] * count

    @pytest.mark.parametrize("value", [b"\x00\x01", b"\x00\xff", b"\xff\xff"])
    async def test_bit_2(self, value):
        """A value other than 0x0000 or 0xFF00 must answer 0x03 and leave the coil."""
        request = pdu_data.PDUwriteSingleCoil(True, 0)
        request.from_bytes(b"\x00\x05\x00\x02" + value)
        result = await request.build_response(
            mock.AsyncMock(return_value=[True]), mock.AsyncMock(return_value=0)
        )
        assert result.function_code == 0x85
        assert isinstance(result, PDUexception)
        assert result.exception_code == ExcCodes.ILLEGAL_VALUE

    @pytest.mark.parametrize(
        ("value", "bit"), [(b"\xff\x00", True), (b"\x00\x00", False)]
    )
    async def test_bit_3(self, value, bit):
        """0xFF00 and 0x0000 are written as ON and OFF."""
        request = pdu_data.PDUwriteSingleCoil(False, 1)
        request.control = ModbusControlBlock()
        request.from_bytes(b"\x01\x05\x00\x02" + value)
        x_set = mock.AsyncMock(return_value=0)
        result = await request.build_response(mock.AsyncMock(return_value=[bit]), x_set)
        assert result.to_bytes() == b"\x01\x05\x00\x02" + value
        x_set.assert_awaited_once_with(1, 5, 2, [bit])

    def test_bit_4(self):
        """Detect conflict byte and bit count."""
        pdu = pdu_data.PDUreadCoils(False, 0)
        assert pdu.from_bytes(b"\x00\x01\x02\x03")

    def test_bit_5(self):
        """Detect write with multiple coils."""
        pdu = pdu_data.PDUwriteSingleCoil(True, 0, address=1, bits=[True, True])
        pdu.count = 1
        with pytest.raises(ModbusIOException):
            pdu.to_bytes()

    def test_bit_6(self):
        """The largest write count must keep the PDU within 253 bytes."""
        assert pdu_data.PDUwriteMultipleCoils.MAX_COUNT == 0x07B0
        pdu = pdu_data.PDUwriteMultipleCoils(True, 0, address=0, bits=[True] * 0x07B0)
        assert len(pdu.to_bytes()) == 253
        with pytest.raises(ModbusIOException, match="count"):
            pdu_data.PDUwriteMultipleCoils(
                True, 0, address=0, bits=[True] * (0x07B0 + 1)
            ).to_bytes()

    @pytest.mark.parametrize("count", [0, 0x07B1, 2000])
    async def test_bit_7(self, count):
        """An out-of-range write quantity must answer 0x03, not silence."""
        byte_count = (count + 7) // 8
        frame = b"\x00\x0f\x00\x00" + count.to_bytes(2, "big") + bytes([byte_count])
        pdu_class = DefinePDU.lookupPduClass(frame)
        assert pdu_class
        pdu = pdu_class(True, 1)
        assert pdu.from_bytes(frame + b"\xff" * byte_count)

    def test_reg_1(self):
        """Detect read with wrong byte count."""
        pdu = pdu_data.PDUreadHoldingRegisters(False, 0)
        assert pdu.from_bytes(b"\x01\x03\x00\x75\x00\x03\x00\x03")
        pdu = pdu_data.PDUwriteMultipleRegisters(True, 0)
        assert pdu.from_bytes(b"\x01\x10\x00\x75\x00\x03\x08\x00\x6f\x00\x79\x00\x83")
        assert pdu.from_bytes(b"\x01\x10\x00\x75\x00\x03\x04\x00\x6f\x00\x79\x00\x83")

    @pytest.mark.parametrize(
        "frame",
        [
            b"\x01\x10\x00\x00\x00\x01\x02\x00\x01\xff",
            b"\x01\x10\x00\x00\x00\x01\x02\x00\x01\x00\x02",
        ],
    )
    def test_write_registers_trailing_bytes(self, frame):
        """Test write multiple registers rejects trailing bytes without raising."""
        pdu = pdu_data.PDUwriteMultipleRegisters(True, 0)
        error = pdu.from_bytes(frame)
        assert error is not None
        assert "packet length" in error

    @pytest.mark.parametrize(
        ("pdu_class", "frame"),
        [
            (pdu_data.PDUreadHoldingRegisters, b"\x01\x03\x00\x00\x00\x00"),
            (pdu_data.PDUreadInputRegisters, b"\x01\x04\x00\x00\x00\x00"),
            (pdu_data.PDUwriteMultipleRegisters, b"\x01\x10\x00\x00\x00\x00\x00"),
            (
                pdu_data.PDUwriteMultipleRegisters,
                b"\x01\x10\x00\x00\x00\x05\x04\x00\x01\x00\x02",
            ),
            (
                pdu_data.PDUwriteMultipleRegisters,
                b"\x01\x10\x00\x00\x00\x01\x04\x00\x01\x00\x02",
            ),
        ],
    )
    def test_reg_5(self, pdu_class, frame):
        """Detect request with quantity 0 or different from byte count."""
        assert pdu_class(True, 0).from_bytes(frame)

    def test_reg_2(self):
        """Detect write with multiple registers."""
        for pdu in (
            pdu_data.PDUwriteSingleRegister(True, 0, address=1, registers=[True, True]),
            pdu_data.PDUwriteMultipleRegisters(
                True, 0, address=1, registers=[True, True]
            ),
        ):
            pdu.count = 1
            with pytest.raises(ModbusIOException):
                pdu.to_bytes()

    def test_reg_3(self):
        """Detect write with multiple registers."""
        for regs in ([], [False] * 122):
            pdu = pdu_data.PDUreadWriteMultipleRegisters(
                True, 0, address=1, registers=regs
            )
            with pytest.raises(ModbusIOException):
                pdu.to_bytes()
        for addr in (-1, 65536):
            pdu = pdu_data.PDUreadWriteMultipleRegisters(
                True, 0, address=1, write_address=addr, registers=[123]
            )
            with pytest.raises(ModbusIOException):
                pdu.to_bytes()
        pdu = pdu_data.PDUreadWriteMultipleRegisters(False, 0)
        assert pdu.from_bytes(b"\x01\x17\x02\x00\x6f\x00\x70")
        pdu = pdu_data.PDUreadWriteMultipleRegisters(True, 0)
        assert pdu.from_bytes(b"\x01\x17\x00\x11\x00\x02\x00\x19\x00\x02\x04\x00\x6f")
        assert pdu.from_bytes(
            b"\x01\x17\x00\x11\x00\x02\x00\x19\x00\x03\x04\x00\x6f\x00\x70"
        )

    def test_reg_3_read_range(self):
        """Test read count up to 125 and a one register response."""
        for count in (1, 2, 122, 125):
            frame = b"\x01\x17" + bytes([count * 2]) + b"\x00\x01" * count
            pdu_class = pdu_data.PDUreadWriteMultipleRegisters
            pdu = pdu_class(False, 0)
            assert pdu_class.calculatePduSize(False, frame) == len(frame)
            assert not pdu.from_bytes(frame)
            assert pdu.count == count
        pdu = pdu_class(False, 0)
        assert not pdu_class.calculatePduSize(False, b"\x01\x17")
        assert not pdu_class.calculatePduSize(False, b"\x01\x17\x02\x00")
        pdu = pdu_class(True, 0)
        request = b"\x01\x17\x00\x11\x00\x02\x00\x19\x00\x02\x04\x00\x6f\x00\x70"
        for size in range(len(request)):
            assert not pdu_class.calculatePduSize(True, request[:size])
        assert pdu_class.calculatePduSize(True, request) == len(request)
        pdu = pdu_class(False, 0, address=1, registers=[1] * 125)
        assert not pdu.verify()
        pdu.registers = [1] * 126
        pdu.count = 126
        assert pdu.verify()

    def test_reg_3_write_count_zero(self):
        """A quantity to write of 0 must answer 0x03 and not be encoded."""
        msg = b"\x01\x17\x00\x00\x00\x01\x00\x00\x00\x00\x00"
        pdu_class = DefinePDU.lookupPduClass(msg)
        assert pdu_class
        pdu = pdu_class(True, 1)
        assert pdu.from_bytes(msg)
        pdu = pdu_data.PDUreadWriteMultipleRegisters(
            True, 1, address=0, count=1, write_address=0, registers=[]
        )
        with pytest.raises(ModbusIOException, match="write count"):
            pdu.to_bytes()

    def test_reg_4(self):
        """Detect write with multiple registers."""
        for masks in ((-1, 0), (0, -1), (0x1FFFF, 0), (0, 0x1FFFF)):
            pdu = pdu_data.PDUmaskWriteRegister(
                True, 0, address=1, and_mask=masks[0], or_mask=masks[1]
            )
            with pytest.raises(ModbusIOException):
                pdu.to_bytes()

    def test_diag_1(self):
        """Detect diag message."""
        pdu = pdu_diag.PDUdiagnostic(True, 0, message=123)
        assert pdu.message == b"\x00\x7b"
        pdu = pdu_diag.PDUdiagnostic(True, 0, message=[123, 0])
        assert pdu.message == b"\x00\x7b\x00\x00"

    async def test_diag_2(self):
        """Detect diag message."""
        pdu = pdu_diag.PDUgetClearModbusPlus(True, 0, getclear=CLEAR_STATISTICS)
        pdu.control = ModbusControlBlock()
        v = mock.AsyncMock()
        await pdu.build_response(v, v)
        pdu = pdu_diag.PDUgetClearModbusPlus(True, 0, getclear=b"\x00\xff")
        with pytest.raises(ModbusIOException):
            pdu.to_bytes()
        pdu = pdu_diag.PDUgetClearModbusPlus(False, 0, getclear=CLEAR_STATISTICS)
        msg = b"\x01\x08\x00\x15\x00\x07\x00\x6c" + bytes([0] * 108)
        assert isinstance(pdu.from_bytes(msg), str)
        msg = b"\x01\x08\x00\x15\x00\x03\x00\x60" + bytes([0] * 108)
        assert isinstance(pdu.from_bytes(msg), str)

    def test_diag_3(self):
        """Test basic bit message encoding/decoding."""
        msg = b"\x00\x2b\x0e\x01\x00\x01\x00\x01\x00\x01\x00"
        pdu_class = DefinePDU.lookupPduClass(msg[:5])
        assert pdu_class
        assert pdu_class == pdu_diag.PDUreadDeviceInformation
        pdu = pdu_class(True, 1)
        assert not pdu.from_bytes(msg[:5])
        assert isinstance(pdu, pdu_class)
        assert pdu_class.calculatePduSize(True, msg) == 5
        pdu = pdu_class(False, 0)
        assert pdu_class.calculatePduSize(False, msg[:7]) == 0
        assert pdu_class.calculatePduSize(False, msg[:8]) == 0
        assert pdu_class.calculatePduSize(False, msg) == 11

    async def test_diag_4(self):
        """Test basic bit message encoding/decoding."""
        TEST_VERSION = b"v2.1.12"
        TEST_MESSAGE = b"\x00\x07Company\x01\x07Product\x02\x07v2.1.12"

        control = ModbusControlBlock()
        control.identity.VendorName = "Company"
        control.identity.ProductCode = "Product"
        control.identity.MajorMinorRevision = TEST_VERSION
        control.identity.update({0x81: ["Test", "Repeated"]})

        handle = pdu_diag.PDUreadDeviceInformation(True, 0)
        handle.control = control
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert isinstance(result, pdu_diag.PDUreadDeviceInformation)
        assert result.information[0x00] == "Company"
        assert result.information[0x01] == "Product"
        assert result.information[0x02] == TEST_VERSION
        with pytest.raises(KeyError):
            _ = result.information[0x81]

        handle = pdu_diag.PDUreadDeviceInformation(
            True, 0, read_code=DeviceInformation.SPECIFIC, object_id=0x00
        )
        handle.control = control
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert result.information == {0x00: "Company"}

        handle = pdu_diag.PDUreadDeviceInformation(
            True, 0, read_code=DeviceInformation.EXTENDED, object_id=0x80
        )
        handle.control = control
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert result.information[0x81] == [
            "Test",
            "Repeated",
        ]
        message = b"\x00\x2b\x0e\x01\x83\x00\x00\x03"
        message += TEST_MESSAGE
        dataset = {
            0x00: "Company",
            0x01: "Product",
            0x02: TEST_VERSION,
        }
        handle = pdu_diag.PDUreadDeviceInformation(
            False, 0, read_code=DeviceInformation.BASIC, information=dataset
        )
        result = handle.to_bytes()
        assert result == message
        assert "PDUreadDeviceInformation" in str(handle)

        dataset = {
            0x00: "Company",
            0x01: "Product",
            0x02: TEST_VERSION,
            0x81: ["Test", "Repeated"],
            0x82: PDUexception(0, 0x01, 0),
        }
        message = b"\x00\x2b\x0e\x03\x83\x00\x00\x06"
        message += TEST_MESSAGE
        message += b"\x81\x04Test\x81\x08Repeated\x82\x03\x00\x81\x00"
        handle = pdu_diag.PDUreadDeviceInformation(
            False,
            0,
            read_code=DeviceInformation.EXTENDED,
            information=dataset,
        )
        result = handle.to_bytes()
        assert result == message
        longstring = (
            "Lorem ipsum dolor sit amet, consectetur adipiscing "
            "elit. Vivamus rhoncus massa turpis, sit amet ultrices"
            " orci semper ut. Aliquam tristique sapien in lacus "
            "pharetra, in convallis nunc consectetur. Nunc velit "
            "elit, vehicula tempus tempus sed. "
        )
        message = b"\x00\x2b\x0e\x01\x83\xff\x80\x03"
        message += TEST_MESSAGE
        dataset = {
            0x00: "Company",
            0x01: "Product",
            0x02: TEST_VERSION,
            0x80: longstring,
        }
        handle = pdu_diag.PDUreadDeviceInformation(
            False, 0, read_code=DeviceInformation.BASIC, information=dataset
        )
        result = handle.to_bytes()
        assert result == message
        assert "PDUreadDeviceInformation" in str(handle)
        message = b"\x00\x2b\x0e\x01\x01\x00\x00\x05"
        message += TEST_MESSAGE
        message += b"\x81\x04Test\x81\x08Repeated\x81\x07Another"
        handle = pdu_diag.PDUreadDeviceInformation(
            False, 0, read_code=0x00, information={}
        )
        handle.from_bytes(message)
        assert handle.read_code == DeviceInformation.BASIC
        assert handle.conformity == 0x01
        assert handle.information[0x00] == b"Company"
        assert handle.information[0x01] == b"Product"
        assert handle.information[0x02] == TEST_VERSION
        assert handle.information[0x81] == [b"Test", b"Repeated", b"Another"]

    def test_diag_device_information_exact_fit_and_reencode(self):
        """Test an object that exactly fills the response is included.

        Encoding the same response again must give the same bytes.
        """
        handle = pdu_diag.PDUreadDeviceInformation(
            False,
            1,
            read_code=DeviceInformation.BASIC,
            information={0x00: b"A" * 245, 0x01: "Product"},
        )
        result = handle.to_bytes()
        assert result[5] == 0xFF  # more follows
        assert result[6] == 0x01  # next object id
        assert result[7] == 1  # number of objects
        assert result[8:] == b"\x00\xf5" + b"A" * 245
        assert handle.more_follows == 0xFF
        assert handle.next_object_id == 0x01
        assert not hasattr(handle, "space_left")
        assert handle.to_bytes() == result
        handle = pdu_diag.PDUreadDeviceInformation(
            False,
            1,
            read_code=DeviceInformation.BASIC,
            information={0x00: b"A" * 245},
        )
        result = handle.to_bytes()
        assert result[5] == 0x00  # nothing more follows
        assert result[7] == 1
        assert handle.more_follows == 0x00
        assert handle.next_object_id == 0x00
        assert handle.to_bytes() == result

    async def test_diag_5(self):
        """Test basic bit message encoding/decoding."""
        handle = pdu_diag.PDUreadDeviceInformation(True, 0)
        handle.read_code = -1
        assert (
            await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        ).function_code == 0xAB
        handle.read_code = 0x05
        assert (
            await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        ).function_code == 0xAB
        handle.read_code = 0x00
        handle.object_id = -1
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert result.exception_code == ExcCodes.ILLEGAL_VALUE
        assert (
            await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        ).function_code == 0xAB
        handle.object_id = 0x100
        assert (
            await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        ).function_code == 0xAB
        control = ModbusControlBlock()
        handle = pdu_diag.PDUreadDeviceInformation(
            True, 0, read_code=DeviceInformation.SPECIFIC, object_id=0x54
        )
        handle.control = control
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert isinstance(result, PDUexception)
        assert result.exception_code == ExcCodes.ILLEGAL_ADDRESS

        control.identity[0xFE] = ""
        handle = pdu_diag.PDUreadDeviceInformation(
            True, 0, read_code=DeviceInformation.SPECIFIC, object_id=0xFE
        )
        handle.control = control
        result = await handle.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert isinstance(result, PDUexception)
        assert result.exception_code == ExcCodes.ILLEGAL_ADDRESS

    def test_diag_6(self):
        """Test ReadDeviceInformation, half message."""
        handle = pdu_diag.PDUreadDeviceInformation(False, 0)
        msg = b"\x01\x2b\x0e\x01\x83\x00\x00\x03\x00\x08\x50\x79\x6d\x6f\x64\x62\x75\x73\x01\x02\x50\x4d\x02\x0a\x34\x2e"
        size = handle.calculatePduSize(False, msg)
        assert not size
        msg += b"\x30\x2e\x30\x64\x65\x76\x31\x37"
        size = handle.calculatePduSize(False, msg)
        assert size == len(msg)

    @pytest.mark.parametrize(
        ("status", "ready"), [(True, b"\x00\x00"), (False, b"\xff\xff")]
    )
    def test_get_comm_event_counter_status(self, status, ready):
        """Test that the status of an event counter response is kept."""
        response = pdu_other.PDUgetCommEventCounter(False, 0, status=status, count=0x12)
        assert response.status is status
        assert response.to_bytes() == b"\x00\x0b" + ready + b"\x00\x12"

    def test_other_1(self):
        """Test get comm event log with events."""
        response = pdu_other.PDUgetCommEventLog(False, 0, events=[0x12, 0x34, 0x56])
        assert (
            response.to_bytes() == b"\x00\x0c\x09\x00\x00\x00\x00\x00\x00\x12\x34\x56"
        )
        response.from_bytes(b"\x00\x0c\x09\x00\x00\x00\x12\x00\x12\x12\x34\x56")
        assert response.status
        assert response.message_count == 0x12
        assert response.event_count == 0x12
        assert response.events == [0x12, 0x34, 0x56]

    async def test_other_2(self):
        """Test report device_id request."""
        with mock.patch("pymodbus.pdu.pdu_other.DeviceInformationFactory") as dif:
            # First test regular identity strings
            identity = {
                0x00: "VN",  # VendorName
                0x01: "PC",  # ProductCode
                0x02: "REV",  # MajorMinorRevision
                0x03: "VU",  # VendorUrl
                0x04: "PN",  # ProductName
                0x05: "MN",  # ModelName
                0x06: "UAN",  # UserApplicationName
                0x07: "RA",  # reserved
                0x08: "RB",  # reserved
            }
            dif.get.return_value = identity
            expected_identity = "-".join(identity.values()).encode()

            request = pdu_other.PDUreportDeviceId(True, 0)
            request.control = ModbusControlBlock()
            response = await request.build_response(mock.AsyncMock(), mock.AsyncMock())
            assert response.identifier == expected_identity

            # Change to byte strings and test again (final result should be the same)
            identity2 = {
                0x00: b"VN",  # VendorName
                0x01: b"PC",  # ProductCode
                0x02: b"REV",  # MajorMinorRevision
                0x03: b"VU",  # VendorUrl
                0x04: b"PN",  # ProductName
                0x05: b"MN",  # ModelName
                0x06: b"UAN",  # UserApplicationName
                0x07: b"RA",  # reserved
                0x08: b"RB",  # reserved
            }
            dif.get.return_value = identity2

            request = pdu_other.PDUreportDeviceId(True, 0)
            request.control = ModbusControlBlock()
            response = await request.build_response(mock.AsyncMock(), mock.AsyncMock())
            assert response.identifier == expected_identity

    async def test_other_3(self):
        """Test report device_id."""
        with mock.patch("pymodbus.pdu.DeviceInformationFactory") as dif:
            dif.get.return_value = {}
            request = pdu_other.PDUreportDeviceId(True, 0)
            request.control = ModbusControlBlock()
            request.from_bytes(b"\x00\x11\x12")
            response = pdu_other.PDUreportDeviceId(
                False,
                0,
                identifier=(
                    await request.build_response(mock.AsyncMock(), mock.AsyncMock())
                ).identifier,
                status=True,
            )

            assert response.to_bytes() == b"\x00\x11\tPymodbus\xff"
            response.from_bytes(b"\tPymodbus\xff")
            assert response.status
            assert response.identifier == b"Pymodbus"
            response.from_bytes(b"\x00\x11\x03\x12\x00\x00")
            assert response.identifier == b"\x12\x00"
            response.status = False
            assert response.to_bytes() == b"\x00\x11\x03\x12\x00\x00"

    async def test_read_exception_status_after_event(self):
        """Test read exception status encodes when event counter is non-zero."""
        control = ModbusControlBlock()
        control.addEvent(RemoteReceiveEvent())
        control.counters.BusMessage += 1
        request = pdu_other.PDUreadExceptionStatus(True, 1)
        request.control = control
        response = await request.build_response(mock.AsyncMock(), mock.AsyncMock())
        assert isinstance(response, pdu_other.PDUreadExceptionStatus)
        assert response.to_bytes() == b"\x01\x07\x01"
        assert response.status == 0x01

    def test_other_4(self):
        """Test decode( to_bytes()) keeps identifier and status unchanged."""
        for identifier, status in ((b"Pymodbus", True), (b"\x12", False)):
            sent = pdu_other.PDUreportDeviceId(
                False, 0, identifier=identifier, status=status
            )
            received = pdu_other.PDUreportDeviceId(False, 0)
            received.from_bytes(sent.to_bytes())
            assert received.identifier == identifier
            assert received.status == status

    def test_other_5(self):
        """Test byte count pointing outside the received data raises."""
        response = pdu_other.PDUreportDeviceId(False, 0)
        for frame in (b"\x00\x11\x00\x12\xff", b"\x00\x11\x04\x12\xff"):
            assert response.from_bytes(frame)

    def test_other_6(self):
        """Test byte count pointing outside the received data raises."""
        response = pdu_other.PDUreadFifoQueue(False, 0)
        assert response.calculatePduSize(False, b"\x01\x18\x00") == 0

    def test_file_1(self):
        """Test file record length generation."""
        assert (
            FileRecord(
                file_number=0x01, record_number=0x02, record_data=b"\x00\x01\x02\x04"
            ).record_length
            == 0x02
        )
        with pytest.raises(ModbusException):
            FileRecord(record_length=12, record_data=b"\x00\x01\x02\x04")
        with pytest.raises(ModbusException):
            FileRecord(record_length=11)

    @pytest.mark.parametrize("server", [True, False])
    def test_file_2(self, server):
        """Test basic bit message encoding/decoding."""
        records = [
            FileRecord(
                file_number=0x01, record_number=0x02, record_data=b"\x00\x01\x02\x03"
            )
        ]
        result = pdu_other.PDUreadFileRecord(server, 0, records=records).to_bytes()
        if server:
            assert result == b"\x00\x14\x07\x06\x00\x01\x00\x02\x00\x02"
        else:
            assert result == b"\x00\x14\x06\x05\x06\x00\x01\x02\x03"

    def test_file_3(self):
        """Test pdu_other.PDUreadFileRecord raises ModbusException on oversized byte_count."""
        handle = pdu_other.PDUreadFileRecord(False, 0)
        assert handle.from_bytes(b"\x00\x15\xff\x06\x00\x01\x00\x01\x00\x01")
        assert handle.from_bytes(b"\x00\x15\xff\x06\x00\x01\x00\x00\x00\x01\x00\x00")

    def test_file_4(self):
        """Test pdu_other.PDUreadFifoQueue raises ModbusException on oversized count."""
        handle = pdu_other.PDUreadFileRecord(True, 0)
        assert handle.from_bytes(b"\x00\x14\x07\x06\x00\x01\x00\x02\x00\x00\x00\x00")

    def test_file_5(self):
        """Test basic bit message encoding/decoding."""
        records = [
            FileRecord(
                file_number=0x01, record_number=0x02, record_data=b"\x00\x01\x02\x03"
            )
        ]
        handle = pdu_other.PDUwriteFileRecord(False, 0, records=records)
        result = handle.to_bytes()
        assert result == b"\x00\x15\x0b\x06\x00\x01\x00\x02\x00\x02\x00\x01\x02\x03"

    def test_file_6(self):
        """Test pdu_other.PDUreadFifoQueue raises ModbusException on oversized count."""
        handle = pdu_other.PDUwriteFileRecord(True, 0)
        assert handle.from_bytes(
            b"\x01\x15\x0e\x06\x00\x00\x00\x00\x00\x00\x06\x00\x00\x00\x00\x00\x00\x00"
        )

    def test_file_max_records(self):
        """Test the largest file record requests that fit in a PDU."""
        read = pdu_other.PDUreadFileRecord(True, 1, records=[FileRecord()] * 35)
        assert read.to_bytes()[2] == 0xF5
        write = pdu_other.PDUwriteFileRecord(
            True, 1, records=[FileRecord(record_data=b"\x00" * 244)]
        )
        assert write.to_bytes()[2] == 0xFB

    @pytest.mark.parametrize(
        ("pdu_class", "records"),
        [
            (pdu_other.PDUreadFileRecord, [FileRecord()] * 36),
            (pdu_other.PDUreadFileRecord, [FileRecord(file_number=65536)]),
            (pdu_other.PDUreadFileRecord, [FileRecord(record_number=-1)]),
            (pdu_other.PDUreadFileRecord, [FileRecord(record_length=131072)]),
            (pdu_other.PDUwriteFileRecord, [FileRecord(record_data=b"\x00" * 246)]),
            (
                pdu_other.PDUwriteFileRecord,
                [FileRecord(file_number=65536, record_data=b"\x00\x01")],
            ),
        ],
    )
    def test_file_invalid_records(self, pdu_class, records):
        """Test file records that do not fit in a request raise ModbusException."""
        with pytest.raises(ModbusException):
            pdu_class(True, 1, records=records).to_bytes()

    async def test_file_response_never_raises(self):
        """Test the server answers a write with more bytes than a client may send."""
        data = b"\x15\xfd\x06\x00\x01\x00\x02\x00\x7b" + b"\x00" * 246
        request = pdu_other.PDUwriteFileRecord(True, 1)
        assert not request.from_bytes(b"\x01" + data)
        response = await request.build_response(None, None)  # type: ignore[arg-type]
        assert response.to_bytes() == b"\x01" + data

    @pytest.mark.parametrize("server", [True, False])
    @pytest.mark.parametrize(
        ("frame", "records"),
        [
            (  # spec 6.15 example, write 3 registers to file 4 record 7
                b"\x01\x15\x0d\x06\x00\x04\x00\x07\x00\x03\x06\xaf\x04\xbe\x10\x0d",
                [(4, 7, 3, b"\x06\xaf\x04\xbe\x10\x0d")],
            ),
            (
                b"\x01\x15\x16\x06\x00\x04\x00\x07\x00\x03\x06\xaf\x04\xbe\x10\x0d"
                b"\x06\x00\x03\x00\x09\x00\x01\x12\x34",
                [(4, 7, 3, b"\x06\xaf\x04\xbe\x10\x0d"), (3, 9, 1, b"\x12\x34")],
            ),
        ],
    )
    def test_file_6_record_data(self, server, frame, records):
        """Test write file record decodes the record data of each record."""
        handle = pdu_other.PDUwriteFileRecord(server, 1)
        assert not handle.from_bytes(frame)
        assert [
            (rec.file_number, rec.record_number, rec.record_length, rec.record_data)
            for rec in handle.records
        ] == records
        assert handle.to_bytes() == frame

    def test_file_7(self):
        """Test pdu_other.PDUreadFifoQueue raises ModbusException on oversized count."""
        handle = pdu_other.PDUreadFifoQueue(False, 0)
        assert handle.from_bytes(bytes([0x00, 0x18, 0x00, 0x00, 0xFF, 0xFF]))

    def test_file_8(self):
        """Test pdu_other.PDUreadFifoQueue raises ModbusException on oversized count."""
        handle = pdu_other.PDUreadFifoQueue(False, 0)
        assert handle.from_bytes(b"\x01\x18\x00\x06\x00\x02\x00\x7b\x01\xc8\x00")
        assert handle.from_bytes(b"\x01\x18\x00\x06\x00\x04\x00\x7b\x01\xc8")

    @pytest.mark.parametrize(
        ("server", "frame"),
        [
            (True, b"\x00\x14\x14\x10"),  # read file record, byte count past the frame
            (True, b"\x00\x14\x15\x10"),  # write file record, byte count past the frame
            (
                False,
                b"\x00\x14\x18\x00\x06\x00\x05\x00\x01",
            ),  # fifo count past the frame
        ],
    )
    def test_file_9(self, server, frame):
        """Test bad file record frames fail like other undecodable frames."""
        pdu_class = DefinePDU.lookupPduClass(frame)
        assert pdu_class
        pdu = pdu_class(server, 1)
        assert pdu.from_bytes(frame)

    @pytest.mark.parametrize(
        ("pdu_class", "frame"),
        [
            (
                pdu_other.PDUreadFileRecord,
                b"\x01\x14\x07\x05\x00\x04\x00\x01\x00\x02",
            ),
            (  # only the second record is wrong
                pdu_other.PDUreadFileRecord,
                b"\x01\x14\x0e\x06\x00\x04\x00\x01\x00\x02\x07\x00\x03\x00\x09\x00\x02",
            ),
            (
                pdu_other.PDUwriteFileRecord,
                b"\x01\x15\x09\x05\x00\x04\x00\x07\x00\x01\x06\xaf",
            ),
            (  # only the second record is wrong
                pdu_other.PDUwriteFileRecord,
                b"\x01\x15\x12\x06\x00\x04\x00\x07\x00\x01\x06\xaf"
                b"\x07\x00\x03\x00\x09\x00\x01\x12\x34",
            ),
        ],
    )
    def test_file_reference_type(self, pdu_class, frame):
        """Test a file record request with a reference type other than 6 is rejected."""
        text = pdu_class(True, 1).from_bytes(frame)
        assert text
        assert "reference type" in text

    def test_file_10(self):
        """Test file record."""
        # record = FileRecord(file_number=0x04, record_number=0x01, record_length=0x02)
        request = (
            b"\x00\x14\x0e\x06\x00\x04\x00\x01\x00\x02\x06\x00\x03\x00\x09\x00\x02"
        )
        handle = pdu_other.PDUreadFileRecord(True, 0)
        handle.from_bytes(request)
        # assert handle.records[0] == record
        assert [
            (rec.file_number, rec.record_number, rec.record_length)
            for rec in handle.records
        ] == [(4, 1, 2), (3, 9, 2)]
        handle.from_bytes(b"\x00\x14\x07\x06\x00\x04\x00\x01\x00\x03")
        assert handle.records[0].record_length == 3
        assert handle.to_bytes() == b"\x00\x14\x07\x06\x00\x04\x00\x01\x00\x03"
