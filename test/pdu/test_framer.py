"""Test framer."""

from unittest import mock

import pytest

from pymodbus.pdu import (
    FRAMER_NAME_TO_CLASS,
    DefinePDU,
    FramerAscii,
    FramerBase,
    FramerRTU,
    FramerSocket,
    FramerType,
    ModbusControlBlock,
    ModbusPdu,
    PDUreadHoldingRegisters,
    PDUreadInputRegisters,
    PDUreadWriteMultipleRegisters,
    PDUreturnQueryData,
    PDUwriteMultipleCoils,
    PDUwriteMultipleRegisters,
)


@pytest.fixture(name="entry")
def prepare_entry():
    """Return framer_type."""
    return FramerType.RTU


@pytest.fixture(name="is_server")
def prepare_is_server():
    """Return client/server."""
    return False


@pytest.fixture(name="test_framer")
async def prepare_test_framer(entry, is_server):
    """Return framer object."""
    return FRAMER_NAME_TO_CLASS[entry](is_server, None)


class TestFramer:
    """Test module."""

    def test_frame_0(self):
        """Test FramerBase."""
        base = FramerBase(True, None)
        base.intern_decode(bytearray())
        base.intern_encode(b"", 0)

    @pytest.mark.parametrize(("is_server"), [True, False])
    @pytest.mark.parametrize(("entry"), list(FramerType))
    def test_frame_1(self, test_framer):
        """Test FramerBase."""
        test_framer.intern_decode(bytearray())
        test_framer.intern_encode(b"", 0)

    @pytest.mark.parametrize(
        ("func", "test_compare", "expect"),
        [
            (FramerAscii.check_LRC, 0x1C, True),
            (FramerAscii.check_LRC, 0x0C, False),
            (FramerAscii.compute_LRC, None, 0x1C),
            (FramerRTU.check_CRC, 0xE2DB, True),
            (FramerRTU.check_CRC, 0xDBE2, False),
            (FramerRTU.compute_CRC, None, 0xE2DB),
        ],
    )
    def test_frame_2(self, func, test_compare, expect):
        """Test check_LRC."""
        data = b"\x12\x34\x23\x45\x34\x56\x45\x67"
        assert expect == func(data, test_compare) if test_compare else func(data)

    def test_frame_3(self):
        """Test combined compute/check LRC."""
        data = b"\x12\x34\x23\x45\x34\x56\x45\x67"
        assert FramerAscii.compute_LRC(data) == 0x1C
        assert FramerAscii.check_LRC(data, 0x1C)

    def test_frame_4(self):
        """Test the crc16 table is prefilled."""
        assert len(FramerRTU.crc16_table) == 256
        assert isinstance(FramerRTU.crc16_table[0], int)
        assert isinstance(FramerRTU.crc16_table[255], int)

    @pytest.mark.parametrize(
        ("framer", "tids"),
        [
            (FramerBase, [(0, 0), (1, 0), (65000, 0)]),
            (FramerSocket, [(0, 1), (1, 2), (64999, 65000), (65000, 1)]),
            (FramerRTU, [(0, 0), (1, 0), (65000, 0)]),
            (FramerAscii, [(0, 0), (1, 0), (65000, 0)]),
        ],
    )
    def test_next_transaction_id(self, framer, tids):
        """Test transaction id sequence of each framer."""
        test_framer = framer(False, None)
        for previous, expected in tids:
            assert test_framer.next_transaction_id(previous) == expected

    def test_frame_5(self):
        """Test combined compute/check CRC."""
        data = b"\x12\x34\x23\x45\x34\x56\x45\x67"
        assert FramerRTU.compute_CRC(data) == 0xE2DB
        assert FramerRTU.check_CRC(data, 0xE2DB)

    async def test_frame_6(self):
        """Test handleFrame."""
        test_framer = FramerRTU(True, None)
        msg = b"\xfe\x04\x00\x03\x00\x01\xd5\xc5"
        used_len, pdu = test_framer.handleFrame(msg, 0, 0)
        assert used_len == len(msg)
        assert isinstance(pdu, PDUreadInputRegisters)

    def test_frame_7(self):
        """Test ASCII framer encode uses the configured delimiter."""
        control = ModbusControlBlock()
        control.delimiter = b"="
        framer = FramerAscii(False, lambda x: control)
        assert (
            framer.intern_encode(b"\x00\x03\x00\x7c\x00\x02", 0)
            == b":0003007C00027F\r="
        )

    def test_frame_8(self):
        """Test ASCII framer decode uses the configured delimiter."""
        control = ModbusControlBlock()
        control.delimiter = b"="
        framer = FramerAscii(True, lambda x: control)
        used_len, dev_id, tr_id, payload = framer.intern_decode(
            bytearray(b":0003007C00027F\r=")
        )
        assert used_len == len(b":0003007C00027F\r=")
        assert dev_id == 0
        assert tr_id == 0
        assert payload == b"\x00\x03\x00\x7c\x00\x02"

    def test_frame_control(self):
        """Test ASCII framer uses the control block it is given."""
        control = mock.Mock(spec=ModbusControlBlock)
        control.delimiter = b"="
        framer = FramerAscii(True, lambda x: control)
        frame = b":0003007C00027F\r="
        assert framer.intern_encode(b"\x00\x03\x00\x7c\x00\x02", 0) == frame
        assert framer.intern_decode(bytearray(frame))[3] == b"\x00\x03\x00\x7c\x00\x02"


class TestFramerType:
    """Test classes."""

    @pytest.mark.parametrize(
        ("frame", "frame_expected"),
        [
            (
                FramerAscii,
                [
                    b":0003007C00027F\r\n",
                    b":000304008D008EDE\r\n",
                    b":0083027B\r\n",
                    b":1103007C00026E\r\n",
                    b":110304008D008ECD\r\n",
                    b":1183026A\r\n",
                    b":FF03007C000280\r\n",
                    b":FF0304008D008EDF\r\n",
                    b":FF83027C\r\n",
                    b":0003007C00027F\r\n",
                    b":000304008D008EDE\r\n",
                    b":0083027B\r\n",
                    b":1103007C00026E\r\n",
                    b":110304008D008ECD\r\n",
                    b":1183026A\r\n",
                    b":FF03007C000280\r\n",
                    b":FF0304008D008EDF\r\n",
                    b":FF83027C\r\n",
                    b":0003007C00027F\r\n",
                    b":000304008D008EDE\r\n",
                    b":0083027B\r\n",
                    b":1103007C00026E\r\n",
                    b":110304008D008ECD\r\n",
                    b":1183026A\r\n",
                    b":FF03007C000280\r\n",
                    b":FF0304008D008EDF\r\n",
                    b":FF83027C\r\n",
                ],
            ),
            (
                FramerRTU,
                [
                    b"\x00\x03\x00\x7c\x00\x02\x04\x02",
                    b"\x00\x03\x04\x00\x8d\x00\x8e\xfa\xbc",
                    b"\x00\x83\x02\x91\x31",
                    b"\x11\x03\x00\x7c\x00\x02\x07\x43",
                    b"\x11\x03\x04\x00\x8d\x00\x8e\xfb\xbd",
                    b"\x11\x83\x02\xc1\x34",
                    b"\xff\x03\x00\x7c\x00\x02\x10\x0d",
                    b"\xff\x03\x04\x00\x8d\x00\x8e\xf5\xb3",
                    b"\xff\x83\x02\xa1\x01",
                    b"\x00\x03\x00\x7c\x00\x02\x04\x02",
                    b"\x00\x03\x04\x00\x8d\x00\x8e\xfa\xbc",
                    b"\x00\x83\x02\x91\x31",
                    b"\x11\x03\x00\x7c\x00\x02\x07\x43",
                    b"\x11\x03\x04\x00\x8d\x00\x8e\xfb\xbd",
                    b"\x11\x83\x02\xc1\x34",
                    b"\xff\x03\x00\x7c\x00\x02\x10\x0d",
                    b"\xff\x03\x04\x00\x8d\x00\x8e\xf5\xb3",
                    b"\xff\x83\x02\xa1\x01",
                    b"\x00\x03\x00\x7c\x00\x02\x04\x02",
                    b"\x00\x03\x04\x00\x8d\x00\x8e\xfa\xbc",
                    b"\x00\x83\x02\x91\x31",
                    b"\x11\x03\x00\x7c\x00\x02\x07\x43",
                    b"\x11\x03\x04\x00\x8d\x00\x8e\xfb\xbd",
                    b"\x11\x83\x02\xc1\x34",
                    b"\xff\x03\x00\x7c\x00\x02\x10\x0d",
                    b"\xff\x03\x04\x00\x8d\x00\x8e\xf5\xb3",
                    b"\xff\x83\x02\xa1\x01",
                ],
            ),
            (
                FramerSocket,
                [
                    b"\x00\x00\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02",
                    b"\x00\x00\x00\x00\x00\x07\x00\x03\x04\x00\x8d\x00\x8e",
                    b"\x00\x00\x00\x00\x00\x03\x00\x83\x02",
                    b"\x00\x00\x00\x00\x00\x06\x11\x03\x00\x7c\x00\x02",
                    b"\x00\x00\x00\x00\x00\x07\x11\x03\x04\x00\x8d\x00\x8e",
                    b"\x00\x00\x00\x00\x00\x03\x11\x83\x02",
                    b"\x00\x00\x00\x00\x00\x06\xff\x03\x00\x7c\x00\x02",
                    b"\x00\x00\x00\x00\x00\x07\xff\x03\x04\x00\x8d\x00\x8e",
                    b"\x00\x00\x00\x00\x00\x03\xff\x83\x02",
                    b"\x0c\x05\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02",
                    b"\x0c\x05\x00\x00\x00\x07\x00\x03\x04\x00\x8d\x00\x8e",
                    b"\x0c\x05\x00\x00\x00\x03\x00\x83\x02",
                    b"\x0c\x05\x00\x00\x00\x06\x11\x03\x00\x7c\x00\x02",
                    b"\x0c\x05\x00\x00\x00\x07\x11\x03\x04\x00\x8d\x00\x8e",
                    b"\x0c\x05\x00\x00\x00\x03\x11\x83\x02",
                    b"\x0c\x05\x00\x00\x00\x06\xff\x03\x00\x7c\x00\x02",
                    b"\x0c\x05\x00\x00\x00\x07\xff\x03\x04\x00\x8d\x00\x8e",
                    b"\x0c\x05\x00\x00\x00\x03\xff\x83\x02",
                ],
            ),
        ],
    )
    @pytest.mark.parametrize(
        ("inx1", "data"),
        [
            (
                0,
                b"\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                1,
                b"\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                2,
                b"\x83\x02",
            ),  # Exception
        ],
    )
    @pytest.mark.parametrize(
        ("inx2", "dev_id"),
        [
            (0, 0),
            (3, 17),
            (6, 255),
        ],
    )
    @pytest.mark.parametrize(
        ("inx3", "tr_id"),
        [
            (0, 0),
            (9, 3077),
        ],
    )
    def test_encode_type(
        self, frame, frame_expected, data, dev_id, tr_id, inx1, inx2, inx3
    ):
        """Test encode method."""
        frame_obj = frame(False, None)
        expected = frame_expected[inx1 + inx2 + inx3]
        encoded_data = frame_obj.intern_encode(dev_id.to_bytes(1, "big") + data, tr_id)
        assert encoded_data == expected

    @pytest.mark.parametrize(
        ("entry", "is_server", "data", "dev_id", "tr_id", "expected"),
        [
            (
                FramerType.ASCII,
                True,
                b":0003007C00027F\r\n",
                0,
                0,
                b"\x00\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.ASCII,
                False,
                b":000304008D008EDE\r\n",
                0,
                0,
                b"\x00\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.ASCII,
                False,
                b":0083027B\r\n",
                0,
                0,
                b"\x00\x83\x02",
            ),  # Exception
            (
                FramerType.ASCII,
                True,
                b":1103007C00026E\r\n",
                17,
                0,
                b"\x11\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.ASCII,
                False,
                b":110304008D008ECD\r\n",
                17,
                0,
                b"\x11\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.ASCII,
                False,
                b":1183026A\r\n",
                17,
                0,
                b"\x11\x83\x02",
            ),  # Exception
            (
                FramerType.ASCII,
                True,
                b":FF03007C000280\r\n",
                255,
                0,
                b"\xff\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.ASCII,
                False,
                b":FF0304008D008EDF\r\n",
                255,
                0,
                b"\xff\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.ASCII,
                False,
                b":FF83027C\r\n",
                255,
                0,
                b"\xff\x83\x02",
            ),  # Exception
            (
                FramerType.RTU,
                True,
                b"\x00\x03\x00\x7c\x00\x02\x04\x02",
                0,
                0,
                b"\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.RTU,
                False,
                b"\x00\x03\x04\x00\x8d\x00\x8e\xfa\xbc",
                0,
                0,
                b"\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.RTU,
                False,
                b"\x00\x83\x02\x91\x31",
                0,
                0,
                b"\x83\x02",
            ),  # Exception
            (
                FramerType.RTU,
                True,
                b"\x11\x03\x00\x7c\x00\x02\x07\x43",
                17,
                0,
                b"\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.RTU,
                False,
                b"\x11\x03\x04\x00\x8d\x00\x8e\xfb\xbd",
                17,
                0,
                b"\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.RTU,
                False,
                b"\x11\x83\x02\xc1\x34",
                17,
                0,
                b"\x83\x02",
            ),  # Exception
            (
                FramerType.RTU,
                True,
                b"\xff\x03\x00|\x00\x02\x10\x0d",
                255,
                0,
                b"\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.RTU,
                False,
                b"\xff\x03\x04\x00\x8d\x00\x8e\xf5\xb3",
                255,
                0,
                b"\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.RTU,
                False,
                b"\xff\x83\x02\xa1\x01",
                255,
                0,
                b"\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x00\x00\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02",
                0,
                0,
                b"\x00\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x07\x00\x03\x04\x00\x8d\x00\x8e",
                0,
                0,
                b"\x00\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x03\x00\x83\x02",
                0,
                0,
                b"\x00\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x00\x00\x00\x00\x00\x06\x11\x03\x00\x7c\x00\x02",
                17,
                0,
                b"\x11\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x07\x11\x03\x04\x00\x8d\x00\x8e",
                17,
                0,
                b"\x11\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x03\x11\x83\x02",
                17,
                0,
                b"\x11\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x00\x00\x00\x00\x00\x06\xff\x03\x00\x7c\x00\x02",
                255,
                0,
                b"\xff\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x07\xff\x03\x04\x00\x8d\x00\x8e",
                255,
                0,
                b"\xff\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x00\x00\x00\x00\x00\x03\xff\x83\x02",
                255,
                0,
                b"\xff\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x0c\x05\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02",
                0,
                3077,
                b"\x00\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x07\x00\x03\x04\x00\x8d\x00\x8e",
                0,
                3077,
                b"\x00\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x03\x00\x83\x02",
                0,
                3077,
                b"\x00\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x0c\x05\x00\x00\x00\x06\x11\x03\x00\x7c\x00\x02",
                17,
                3077,
                b"\x11\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x07\x11\x03\x04\x00\x8d\x00\x8e",
                17,
                3077,
                b"\x11\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x03\x11\x83\x02",
                17,
                3077,
                b"\x11\x83\x02",
            ),  # Exception
            (
                FramerType.SOCKET,
                True,
                b"\x0c\x05\x00\x00\x00\x06\xff\x03\x00\x7c\x00\x02",
                255,
                3077,
                b"\xff\x03\x00\x7c\x00\x02",
            ),  # Request
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x07\xff\x03\x04\x00\x8d\x00\x8e",
                255,
                3077,
                b"\xff\x03\x04\x00\x8d\x00\x8e",
            ),  # Response
            (
                FramerType.SOCKET,
                False,
                b"\x0c\x05\x00\x00\x00\x03\xff\x83\x02",
                255,
                3077,
                b"\xff\x83\x02",
            ),  # Exception
        ],
    )
    @pytest.mark.parametrize(
        ("split"),
        [
            "no",
            "half",
            "single",
        ],
    )
    async def test_decode_type(
        self, entry, test_framer, data, dev_id, tr_id, expected, split
    ):
        """Test encode method."""
        if entry == FramerType.RTU:
            return
        if split == "no":
            used_len, res_dev_id, res_tid, res_data = test_framer.intern_decode(
                bytearray(data)
            )
        elif split == "half":
            split_len = int(len(data) / 2)
            used_len, res_dev_id, res_tid, res_data = test_framer.intern_decode(
                bytearray(data[0:split_len])
            )
            assert not used_len
            assert not res_data
            assert not res_dev_id
            assert not res_tid
            used_len, res_dev_id, res_tid, res_data = test_framer.intern_decode(
                bytearray(data)
            )
        else:
            last = len(data)
            for i in range(0, last - 1):
                used_len, res_dev_id, res_tid, res_data = test_framer.intern_decode(
                    bytearray(data[0 : i + 1])
                )
                assert not used_len
                assert not res_data
                assert not res_dev_id
                assert not res_tid
            used_len, res_dev_id, res_tid, res_data = test_framer.intern_decode(
                bytearray(data)
            )
        assert used_len == len(data)
        assert res_data == expected
        assert dev_id == res_dev_id
        assert tr_id == res_tid

    @pytest.mark.parametrize(
        ("entry", "data", "exp"),
        [
            (
                FramerType.ASCII,
                b":0003007C00017F\r\n",
                [  # bad crc
                    (17, b""),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00027F\r\n:0003007C00027F\r\n",
                [  # double good crc
                    (17, b"\x00\x03\x00\x7c\x00\x02"),
                    (17, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00017F\r\n:0003007C00027F\r\n",
                [  # bad crc + good CRC
                    (34, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.ASCII,
                b"abc:0003007C00027F\r\n",
                [  # garble in front
                    (20, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00017F\r\nabc",
                [  # bad crc, garble after
                    (17, b""),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00017F\r\nabcdefghijkl",
                [  # bad crc, garble after
                    (29, b""),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00027F\r\nabc",
                [  # good crc, garble after
                    (17, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C00017F\r\n:0003",
                [  # bad crc, part second framer
                    (17, b""),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003G07C00027F\r\n:0003007C00027F\r\n",
                [  # non hex frame + good frame
                    (34, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.ASCII,
                b":0003007C:0003007C00027F\r\n",
                [  # truncated frame restarted by a new start + good frame
                    (26, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.SOCKET,
                b"\x00\x00\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02\x00\x00\x00\x00\x00\x06\x00\x03\x00\x7c\x00\x02",
                [  # double good crc
                    (12, b"\x00\x03\x00\x7c\x00\x02"),
                    (12, b"\x00\x03\x00\x7c\x00\x02"),
                ],
            ),
            (
                FramerType.SOCKET,
                b"\x0c\x05\x00\x00\x00\x02\xff\x83\x02",
                [  # Exception
                    (9, b"\xff\x83\x02"),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\x91\x21",
                [  # bad crc
                    (5, b""),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\xf0\x91\x31",
                [  # dummy char in stream, bad crc
                    (6, b""),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\x91\x21\x00\x83\x02\x91\x31",
                [  # bad crc + good CRC
                    (10, b"\x00\x83\x02"),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\xf0\x91\x31\x00\x83\x02\x91\x31",
                [  # dummy char in stream, bad crc  + good CRC
                    (11, b"\x00\x83\x02"),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x91\x31\x00\x83\x02\x91\x31",
                [  # missing char in stream + good CRC
                    (9, b"\x00\x83\x02"),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\x91\x21\x00\x00\x00",
                [  # bad crc + unknown function codes
                    (8, b""),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00" * 10
                + b"\x01\x03\xfa"
                + b"\x00\x11" * 125
                + b"\x00\x00\x00\x83\x02\x91\x31",
                [  # dummy chars, long frame bad crc + good CRC
                    (270, b"\x00\x83\x02"),
                ],
            ),
            (
                FramerType.RTU,
                b"\x00\x83\x02\x91\x31\x00\x83\x02\x91\x31",
                [  # double good crc
                    (5, b"\x00\x83\x02"),
                    (5, b"\x00\x83\x02"),
                ],
            ),
        ],
    )
    async def test_decode_complicated(self, test_framer, data, exp):
        """Test encode method."""
        data = bytearray(data)
        for ent in exp:
            used_len, _, _, res_data = test_framer.intern_decode(data)
            assert used_len == ent[0]
            assert res_data == ent[1]

    @pytest.mark.parametrize(
        ("entry", "data", "dev_id", "res_msg"),
        [
            (FramerType.ASCII, b"\x01\x01\x05\x04\x00\x17", 1, b":010105040017DF\r\n"),
            (FramerType.ASCII, b"\x02\x03\x07\x06\x00\x73", 2, b":0203070600737D\r\n"),
            (FramerType.ASCII, b"\x03\x08\x00\x01", 3, b":03080001F7\r\n"),
            (FramerType.ASCII, b"\x02\x84\x01", 2, b":02840179\r\n"),
            (FramerType.RTU, b"\x02\x01\x01\x00", 2, b"\x02\x01\x01\x00\x51\xcc"),
            (
                FramerType.RTU,
                b"\x11\x03\x06\xae\x41\x56\x52\x43\x40",
                17,
                b"\x11\x03\x06\xae\x41\x56\x52\x43\x40\x49\xad",
            ),
            (
                FramerType.RTU,
                b"\x01\x01\x03\x01\x00\x0a",
                1,
                b"\x01\x01\x03\x01\x00\x0a\xed\x89",
            ),
            (
                FramerType.SOCKET,
                b"\x1f\x01\x05\x04\x00\x17",
                31,
                b"\x00\x05\x00\x00\x00\x06\x07\x01\x05\x04\x00\x17",
            ),
            (
                FramerType.SOCKET,
                b"\x20\x03\x07\x06\x00\x73",
                32,
                b"\x00\x09\x00\x00\x00\x06\x02\x03\x07\x06\x00\x73",
            ),
            (
                FramerType.SOCKET,
                b"\x21\x08\x00\x01",
                33,
                b"\x00\x06\x00\x00\x00\x04\x03\x08\x00\x01",
            ),
            (
                FramerType.SOCKET,
                b"\x22\x84\x01",
                34,
                b"\x00\x08\x00\x00\x00\x03\x04\x84\x01",
            ),
        ],
    )
    def test_roundtrip(self, test_framer, data, dev_id, res_msg):
        """Test encode."""
        msg = test_framer.intern_encode(data, 0)
        res_len, res_dev_id, _, res_data = test_framer.intern_decode(bytearray(msg))
        assert data == res_data
        assert dev_id == res_dev_id
        assert res_len == len(res_msg)

    @pytest.mark.parametrize(("entry"), [FramerType.RTU])
    def test_framer_decode(self, test_framer):
        """Test dummy decode."""
        msg = bytearray()
        res_len, _, _, res_data = test_framer.intern_decode(msg)
        assert not res_len
        assert not res_data

    @pytest.mark.parametrize(("is_server"), [False])
    async def test_handleFrame_no(self, test_framer):
        """Test handleFrame."""
        msg = b"\x00\x01\x00\x00\x00\x01\xfc\x1b"
        with mock.patch.object(test_framer, "intern_decode") as mock_process:
            mock_process.side_effect = [(5, 0, 0, None), (0, 0, 0, None)]
            used_len, pdu = test_framer.handleFrame(msg, 0, 0)
            assert used_len == 5
            assert not pdu

    @pytest.mark.parametrize(("is_server"), [True])
    async def test_handleFrame1(self, test_framer):
        """Test handleFrame."""
        msg = b"\x00\x01\x00\x00\x00\x01\xfc\x1b"
        _, pdu = test_framer.handleFrame(msg, 0, 0)
        assert pdu

    @pytest.mark.parametrize(("is_server"), [True])
    @pytest.mark.parametrize(
        ("entry", "msg"),
        [
            (FramerType.SOCKET, b"\x00\x01\x00\x00\x00\x06\xff\x02\x01\x02\x00\x08"),
            (FramerType.RTU, b"\x00\x01\x00\x00\x00\x01\xfc\x1b"),
            (FramerType.ASCII, b":F7031389000A60\r\n"),
        ],
    )
    def test_handleFrame2(self, test_framer, msg):
        """Test a tcp frame transaction."""
        used_len, pdu = test_framer.handleFrame(msg, 0, 0)
        assert pdu
        assert used_len == len(msg)

    @pytest.mark.parametrize(
        "request_pdu",
        [
            PDUwriteMultipleCoils(True, 1, address=1, bits=[True, False, True]),
            PDUwriteMultipleRegisters(True, 1, address=1, registers=[10, 11]),
            PDUreadWriteMultipleRegisters(
                True,
                1,
                address=1,
                count=2,
                write_address=3,
                registers=[4, 5],
            ),
        ],
    )
    def test_rtu_partial_request_waits_for_more_data(self, request_pdu):
        """Test a request cut before its byte count waits for the rest of the frame."""
        framer = FramerRTU(True, None)
        frame = framer.buildFrame(request_pdu)
        for size in range(1, len(frame)):
            used_len, pdu = framer.handleFrame(frame[:size], 0, 0)
            assert not used_len
            assert not pdu
        used_len, pdu = framer.handleFrame(frame, 0, 0)
        assert used_len == len(frame)
        assert pdu

    @pytest.mark.parametrize("is_request", [True, False])
    @pytest.mark.parametrize(
        "message", [b"\xa5\x37", b"\xde\xad\xbe\xef", bytes(range(32))]
    )
    def test_rtu_partial_query_data_waits_for_more_data(self, is_request, message):
        """Test a Return Query Data frame cut anywhere waits for the rest."""
        framer = FramerRTU(is_request, None)
        frame = framer.buildFrame(PDUreturnQueryData(is_request, 1, message=message))
        for size in range(1, len(frame)):
            used_len, pdu = framer.handleFrame(frame[:size], 0, 0)
            assert not used_len, f"cut {size}"
            assert not pdu, f"cut {size}"
        used_len, pdu = framer.handleFrame(frame, 0, 0)
        assert used_len == len(frame)
        assert isinstance(pdu, PDUreturnQueryData)
        assert pdu.message == message

    def test_rtu_frame_after_garbled_query_data(self):
        """Test a bad Return Query Data frame does not hide the frame after it."""
        framer = FramerRTU(False, None)
        bad = bytearray(
            framer.buildFrame(PDUreturnQueryData(False, 1, message=b"\xa5\x37"))
        )
        bad[-1] ^= 0x01
        good = framer.buildFrame(PDUreadHoldingRegisters(False, 1, registers=[17]))
        used_len, pdu = framer.handleFrame(bytes(bad) + good, 0, 0)
        assert used_len == len(bad) + len(good)
        assert pdu
        assert pdu.registers == [17]

    def test_rtu_garbled_query_data_above_max_size(self):
        """Test a bad Return Query Data frame above the frame size is discarded."""
        framer = FramerRTU(False, None)
        bad = bytearray(
            framer.buildFrame(PDUreturnQueryData(False, 1, message=bytes(300)))
        )
        assert len(bad) > framer.MAX_SIZE
        bad[-1] ^= 0x01
        used_len, pdu = framer.handleFrame(bytes(bad), 0, 0)
        assert used_len > 0
        assert not pdu

    def test_rtu_skip_frame_for_other_device(self):
        """Test a frame for another device does not hide the frame after it."""
        framer = FramerRTU(False, None)
        other = framer.buildFrame(
            PDUreadHoldingRegisters(False, 1, registers=[1000, 1001])
        )
        ours = framer.buildFrame(
            PDUreadHoldingRegisters(False, 2, registers=[2010, 2011])
        )
        used_len, pdu = framer.handleFrame(other + ours, 2, 0)
        assert used_len == len(other + ours)
        assert pdu
        assert pdu.dev_id == 2
        assert pdu.registers == [2010, 2011]

        used_len, pdu = framer.handleFrame(other + ours[:5], 2, 0)
        assert used_len == len(other)
        assert not pdu

        used_len, pdu = framer.handleFrame(other + b"\x00", 2, 0)
        assert used_len == len(other)
        assert not pdu

    @pytest.mark.parametrize("entry", list(FramerType))
    def test_handle_frame_decodes_in_place(self, entry):
        """Test handleFrame keeps decoding from one shrinking bytearray."""
        framer = FRAMER_NAME_TO_CLASS[entry](False, None)
        other = framer.intern_encode(b"\x02\x03\x02\x00\x0a", 1)
        ours = framer.intern_encode(b"\x01\x03\x02\x00\x0a", 1)
        data = other * 3 + ours
        seen = []
        intern_decode = framer.intern_decode

        def spy(buffer):
            seen.append((buffer, len(buffer)))
            return intern_decode(buffer)

        with mock.patch.object(framer, "intern_decode", side_effect=spy):
            used_len, pdu = framer.handleFrame(data, 1, 0)
        assert used_len == len(data)
        assert pdu
        assert pdu.dev_id == 1
        assert len(seen) == 4
        assert all(isinstance(buffer, bytearray) for buffer, _ in seen)
        assert len({id(buffer) for buffer, _ in seen}) == 1
        assert [size for _, size in seen] == [
            len(data) - i * len(other) for i in range(4)
        ]

    def test_ascii_garbage_without_copy(self, peak_memory):
        """Test the rest of the data is not copied for each bad frame start (#3219)."""
        data = bytearray(b":" * 65536)
        size = len(data)
        framer = FramerAscii(True, None)
        result, peak = peak_memory(framer.intern_decode, data)
        assert result == (65529, 0, 0, framer.EMPTY)
        assert peak < size / 2

    def test_rtu_zero_filled_without_copy(self, peak_memory):
        """Test the rest of the data is not copied for each skipped byte (#3219)."""
        data = bytearray(b"\x00" * 65536)
        size = len(data)
        framer = FramerRTU(True, None)
        result, peak = peak_memory(framer.intern_decode, data)
        assert result == (0, 0, 0, framer.EMPTY)
        assert peak < size / 2

    def test_rtu_garbage_without_copy(self, peak_memory):
        """Test CRC candidates do not copy the rest of the data (#3219)."""
        data = bytearray(b"\xf0\x03" * 5120)
        size = len(data)
        framer = FramerRTU(True, None)
        result, peak = peak_memory(framer.intern_decode, data)
        assert result == (size, 0, 0, framer.EMPTY)
        assert peak < size / 2

    @pytest.mark.parametrize(
        ("entry", "text_len"),
        [
            (FramerType.SOCKET, 10),
            (FramerType.RTU, 10),
            (FramerType.RTU, 300),
            (FramerType.ASCII, 10),
        ],
    )
    def test_custom_pdu_gets_bytes(self, entry, text_len):
        """Test a custom PDU can use methods which only bytes have."""

        class TextPdu(ModbusPdu):
            """Zero terminated text."""

            function_code = 0x41

            @classmethod
            def decode_sub_function_code(cls, data: bytes) -> int:
                """Decode sub function code."""
                assert isinstance(data, bytes)
                return -1 if data.startswith(b"\x01\x41") else 0

            @classmethod
            def calculatePduSize(cls, is_request: bool, data: bytes) -> int:
                """Calculate the size of a PDU."""
                assert isinstance(data, bytes)
                return data.find(b"\x00") + 1

            def from_bytes(self, data: bytes) -> str | None:
                """Decode message."""
                assert isinstance(data, bytes)
                self.text = data[2:-1].decode()
                return None

        framer = FRAMER_NAME_TO_CLASS[entry](False, None)
        text = "x" * text_len
        frame = framer.intern_encode(b"\x01\x41" + text.encode() + b"\x00", 1)
        with mock.patch.dict(DefinePDU.pdu_table, {0x41: TextPdu}):
            used_len, pdu = framer.handleFrame(frame * 2, 0, 0)
        assert used_len == len(frame)
        assert isinstance(pdu, TextPdu)
        assert pdu.text == text

    def test_rtu_pdu_without_fixed_length(self):
        """Test a PDU which uses all data, can be longer than a normal frame."""
        framer = FramerRTU(True, None)
        frame = framer.buildFrame(PDUreturnQueryData(True, 1, message=b"x" * 300))
        used_len, pdu = framer.handleFrame(frame, 0, 0)
        assert used_len == len(frame)
        assert isinstance(pdu, PDUreturnQueryData)
        assert pdu.message == b"x" * 300

    def test_rtu_frame_after_stray_byte(self):
        """Test a stray byte before a frame does not hide the frame."""
        framer = FramerRTU(True, None)
        request = framer.buildFrame(
            PDUreadHoldingRegisters(True, 1, address=0, count=2)
        )
        used_len, pdu = framer.handleFrame(request + b"\x00", 0, 0)
        assert used_len == len(request)
        assert pdu
        used_len, pdu = framer.handleFrame(b"\x00" + request, 0, 0)
        assert used_len == len(request) + 1
        assert pdu
        assert pdu.dev_id == 1

    def test_rtu_fixed_size_pdu_after_stray_byte(self):
        """Test a pdu size that ignores the data length waits for the crc."""
        framer = FramerRTU(True, None)
        data = b"\x00" + framer.buildFrame(
            PDUreadHoldingRegisters(True, 0, address=0, count=1)
        )
        with mock.patch.object(
            PDUreadHoldingRegisters, "calculatePduSize", return_value=6
        ):
            used_len, pdu = framer.handleFrame(data[:-1], 0, 0)
            assert not used_len
            assert not pdu
            used_len, pdu = framer.handleFrame(data, 0, 0)
        assert used_len == len(data)
        assert pdu

    @pytest.mark.parametrize(
        ("garbage", "crc_checks"),
        [(b"\xf0\x03" * 5120, 265), (b"\xf0\x03\x00\x00" * 2560, 133)],
    )
    def test_rtu_injected_garbage(self, garbage, crc_checks):
        """Test injected garbage is voided after a bounded number of crc checks."""
        framer = FramerRTU(True, None)
        with mock.patch.object(
            FramerRTU, "check_CRC", wraps=FramerRTU.check_CRC
        ) as check_crc:
            used_len, pdu = framer.handleFrame(garbage, 0, 0)
        assert used_len == len(garbage)
        assert not pdu
        assert check_crc.call_count == crc_checks

    @pytest.mark.parametrize("msg", [b":ZZ0300010001FB\r\n", b":0Z0300010001FB\r\n"])
    def test_ascii_non_hex_device_id(self, msg):
        """Test a non hex device id is skipped like any other bad hex."""
        used_len, pdu = FramerAscii(True, None).handleFrame(msg, 0, 0)
        assert used_len == len(msg)
        assert not pdu

    @pytest.mark.parametrize(
        "stub", [b":", b":0", b":Z", b":01:", b":01:0", b":ZZ", b":0Z"]
    )
    def test_ascii_frame_after_stray_start(self, stub):
        """Test a stray start before a valid ASCII frame does not hide the frame."""
        frame = b":010304000A0102EB\r\n"
        data = stub + frame
        used_len, pdu = FramerAscii(False, None).handleFrame(data, 0, 0)
        assert used_len == len(data)
        assert pdu
        assert pdu.dev_id == 1
        assert pdu.registers == [10, 258]

    @pytest.mark.parametrize("fc", [0x07, 0x0B, 0x0C, 0x11])
    def test_socket_short_request_before_next_frame_byte(self, fc):
        """Test a 2-byte-PDU request with one byte of the next frame buffered."""
        frame = b"\x00\x01\x00\x00\x00\x02\x01" + bytes([fc]) + b"\x00"
        used_len, pdu = FramerSocket(True, None).handleFrame(frame, 0, 0)
        assert used_len == 8
        assert pdu
        assert pdu.transaction_id == 1
        assert pdu.dev_id == 1
        assert pdu.function_code == fc

    @pytest.mark.parametrize(
        ("is_request", "frame", "exp_len", "exp_data"),
        [
            (True, b"\x0c\x05\x00\x00\x00\x02\xff\x83\x02", 8, b"\xff\x83"),
            (False, b"\x00\x01\x00\x00\x00\x02\x01\x07\x00", 8, b"\x01\x07"),
            (False, b"\x0c\x05\x00\x00\x00\x02\xff\x83\x02", 9, b"\xff\x83\x02"),
        ],
    )
    def test_socket_nine_byte_leniency_only_for_exception_response(
        self, is_request, frame, exp_len, exp_data
    ):
        """Test the 9-byte leniency applies only to client-side exception responses."""
        used_len, _, _, res_data = FramerSocket(is_request, None).intern_decode(
            bytearray(frame)
        )
        assert used_len == exp_len
        assert res_data == exp_data

    @pytest.mark.parametrize(("is_server"), [True])
    @pytest.mark.parametrize(("half"), [False, True])
    @pytest.mark.parametrize(
        ("entry", "msg", "dev_id", "tid"),
        [
            (
                FramerType.SOCKET,
                b"\x00\x01\x00\x00\x00\x06\xff\x02\x01\x02\x00\x08",
                0xFF,
                1,
            ),
            (FramerType.RTU, b"\x00\x01\x00\x00\x00\x01\xfc\x1b", 0, 0),
            (FramerType.ASCII, b":F7031389000A60\r\n", 0xF7, 0),
        ],
    )
    def test_handleFrame_roundtrip(self, entry, test_framer, msg, dev_id, tid, half):
        """Test a tcp frame transaction."""
        if half:
            data_len = int(len(msg) / 2)
            used_len, pdu = test_framer.handleFrame(msg[:data_len], 0, 0)
            assert not pdu
            assert not used_len
            used_len, result = test_framer.handleFrame(msg, 0, 0)
        else:
            used_len, result = test_framer.handleFrame(msg, 0, 0)
        assert used_len == len(msg)
        assert result
        assert result.dev_id == dev_id
        assert result.transaction_id == tid
        expected = test_framer.intern_encode(result.to_bytes(), 1)
        assert msg == expected

    def test_invalid_protocol_id_for_framer_socket(self):
        """Test that ModbusSocketFramer rejects an invalid Protocol ID."""
        framer = FramerSocket(False, None)
        data = b"\x00\x01\x00\x01\x00\x03\x01\x03\x00"
        msg_len, dev_id, tid, pdu = framer.intern_decode(bytearray(data))
        assert msg_len == 9
        assert dev_id == 0
        assert tid == 0
        assert pdu == framer.EMPTY

    @pytest.mark.parametrize(
        ("length", "used_len"),
        [(0, 9), (1, 9), (258, 0), (259, 9), (0xFFFF, 9)],
    )
    def test_invalid_length_for_framer_socket(self, length, used_len):
        """Test that ModbusSocketFramer rejects a length that does not fit a frame."""
        framer = FramerSocket(False, None)
        data = b"\x00\x01\x00\x00" + length.to_bytes(2, "big") + b"\x01\x03\x00"
        assert framer.intern_decode(bytearray(data)) == (
            used_len,
            0,
            0,
            framer.EMPTY,
        )

    @pytest.mark.parametrize(("entry"), [FramerType.ASCII])
    @pytest.mark.parametrize(("is_server"), [False, True])
    @pytest.mark.parametrize(
        ("msg"),
        [
            (b":0107F\r\n"),
            (b":0107FG\r\n"),
        ],
    )
    def test_framer_ascii_decode(self, test_framer, msg):
        """Test a tcp frame transaction."""
        used_len, pdu = test_framer.handleFrame(msg, 1, 0)
        assert used_len == len(msg)
        assert not pdu
        msg2 = msg + b":0003007C00027F\r\n"
        used_len, pdu = test_framer.handleFrame(msg2, 1, 0)
        assert used_len == len(msg2)
        assert not pdu
