"""Test server working as a device on a RS485 line."""

import asyncio

import pytest

from pymodbus.client import AsyncModbusTcpClient, ModbusTcpClient
from pymodbus.exceptions import ModbusIOException
from pymodbus.framer.base import FramerRTU, FramerSocket


class TestFaultyResponses:
    """Test that server works on a line."""

    good_frame = b"\x00\x01\x00\x00\x00\x05\x00\x03\x02\x00\x01"

    @pytest.fixture(name="framer")
    def fixture_framer(self):
        """Prepare framer."""
        return FramerSocket(False, None)

    def test_ok_frame(self, framer):
        """Test ok frame."""
        used_len, pdu = framer.handleFrame(self.good_frame, 0, 0)
        assert pdu
        assert used_len == len(self.good_frame)

    def test_1917_frame(self):
        """Test invalid frame in issue 1917."""
        recv = b"\x01\x86\x02\x00\x01"
        framer = FramerRTU(False, None)
        used_len, pdu = framer.handleFrame(recv, 0, 0)
        assert not pdu
        assert used_len

    def test_faulty_frame1(self, framer):
        """Test ok frame."""
        faulty_frame = b"\x00\x04\x00\x00\x00\x05\x00\x03\x0a\x00\x04"
        with pytest.raises(ModbusIOException) as exc_info:
            framer.handleFrame(faulty_frame, 0, 0)
        assert exc_info.value.fcode == 0x83
        used_len, pdu = framer.handleFrame(self.good_frame, 0, 0)
        assert pdu
        assert used_len == len(self.good_frame)

    @pytest.mark.parametrize("use_sync", [False, True])
    @pytest.mark.parametrize(
        "faulty_pdu",
        [
            b"\x03\x03\x00\x07",  # byte count too high
            b"\x03\x02\x00\x07\x00",  # extra byte
            b"\x63\x02\x00\x07",  # unknown function code
        ],
    )
    async def test_faulty_response_keeps_connection(self, faulty_pdu, use_sync):
        """Test that a faulty response is skipped, without losing the connection."""
        good_pdu = b"\x03\x02\x00\x07"
        pdus = [faulty_pdu, good_pdu, good_pdu]
        connections = []

        async def device(reader, writer):
            connections.append(writer)
            while request := await reader.read(300):
                pdu = b"\x01" + pdus.pop(0)
                writer.write(request[:4] + len(pdu).to_bytes(2, "big") + pdu)
            writer.close()

        server = await asyncio.start_server(device, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        if use_sync:
            sync_client = ModbusTcpClient("127.0.0.1", port=port, timeout=0.2)

            def read_twice():
                return [
                    sync_client.read_holding_registers(1, device_id=1).registers
                    for _ in range(2)
                ]

            result = await asyncio.to_thread(read_twice)
            await asyncio.to_thread(sync_client.close)
        else:
            client = AsyncModbusTcpClient("127.0.0.1", port=port, timeout=0.2)
            assert await client.connect()
            result = [
                (await client.read_holding_registers(1, device_id=1)).registers
                for _ in range(2)
            ]
            client.close()
        server.close()
        assert result == [[7], [7]]
        assert len(connections) == 1
