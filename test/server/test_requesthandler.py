"""Test server asyncio."""

import asyncio
from unittest import mock

import pytest

from pymodbus import (
    DataType,
    ExcCodes,
    FramerType,
    ModbusException,
    SimData,
    SimDevice,
)
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.pdu import (
    PDUexception,
    PDUreadHoldingRegisters,
    PDUreadWriteMultipleRegisters,
    PDUwriteSingleRegister,
)
from pymodbus.server import ModbusBaseServer, ModbusTcpServer
from pymodbus.simulator.simcore import SimCore
from pymodbus.transport.transport import CommParams, CommType


class TestRequesthandler:
    """Test for the pymodbus.server.startstop module."""

    @pytest.fixture
    async def requesthandler(self):
        """Fixture to provide base_server."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            SimDevice(0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)),
            False,
            False,
            FramerType.SOCKET,
            None,
            None,
            None,
        )
        conn = server.callback_new_connection()
        conn.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        return conn

    async def test_requesthandler(self, requesthandler):
        """Test __init__."""

    async def test_rh_callback_data_undecodable_echoes_identity(self, requesthandler):
        """Undecodable FC exception must echo framing tid/dev_id (#2990)."""
        peer = ("192.0.2.1", 5020)
        data = b"\x00\x0a\x00\x00\x00\x06\x07\x0a\x00\x00\x00\x01"
        data_len = len(data)
        assert data_len == requesthandler.callback_data(data, peer)
        await asyncio.sleep(0.1)
        requesthandler.pdu_send.assert_called_once()
        response = requesthandler.pdu_send.call_args.args[0]
        assert isinstance(response, PDUexception)
        assert response.transaction_id == 0x000A
        assert response.dev_id == 7
        assert response.function_code == 0x8A
        assert response.exception_code == 0x01
        assert requesthandler.pdu_send.call_args.kwargs.get("addr") == peer

    async def test_rh_callback_data_undecodable_without_framing_attrs(
        self, requesthandler
    ):
        """Missing framing attrs fall back to zeros rather than crashing."""
        data = b"a lot of garbage"
        assert len(data) == requesthandler.callback_data(data, None)
        await asyncio.sleep(0.1)
        requesthandler.pdu_send.assert_not_called()

    async def test_rh_callback_data_undecodable_real_socket_frame(self, requesthandler):
        """End-to-end: undecodable socket FC echoes MBAP transaction id."""
        # MBAP: tid=0x1234, pid=0, len=6, uid=1, PDU: FC=0x09 + 4 data bytes
        frame = b"\x12\x34\x00\x00\x00\x06\x01\x09\x00\x00\x00\x01"
        assert len(frame) == requesthandler.callback_data(frame, None)
        await asyncio.sleep(0.1)
        requesthandler.pdu_send.assert_called_once()
        response = requesthandler.pdu_send.call_args.args[0]
        assert isinstance(response, PDUexception)
        assert response.function_code == 0x89
        assert response.exception_code == 0x01
        assert response.transaction_id == 0x1234
        assert response.dev_id == 1

    @pytest.mark.parametrize(
        ("data", "exp_len", "exp_send"),
        [
            (bytes.fromhex("000100000006010300000002"), 12, 1),
            (bytes.fromhex("000200000006010300100001"), 12, 1),
            (bytes.fromhex("000100000006010300000002000200000006010300100001"), 24, 2),
            (bytes.fromhex("0001000000060103000000020002"), 12, 1),
            (bytes.fromhex("000100000006016300000002"), 12, 1),
            (bytes.fromhex("000200000006010300100001000100000006016300000002"), 24, 2),
            (bytes.fromhex("000100000006016300000002000100000006010300000002"), 24, 2),
        ],
    )
    async def test_rh_callback_multi_frame(
        self, requesthandler, data, exp_len, exp_send
    ):
        """Test data can contain multiple frames."""
        assert exp_len == requesthandler.callback_data(data, None)
        await asyncio.sleep(0.1)
        assert exp_send == requesthandler.pdu_send.call_count

    @pytest.mark.parametrize(
        "second",
        [
            "000200000006000300000001",  # valid request
            "000200000006004100000001",  # unknown function code 0x41
        ],
    )
    async def test_rh_reply_goes_to_request_sender(self, requesthandler, second):
        """Each reply goes to the peer that sent its request.

        A UDP server shares one handler between all peers, so a second
        datagram can arrive before the first request is answered.
        """
        peer_a = ("192.0.2.1", 5020)
        peer_b = ("192.0.2.2", 5020)
        requesthandler.callback_data(bytes.fromhex("000100000006000300000001"), peer_a)
        requesthandler.callback_data(bytes.fromhex(second), peer_b)
        await asyncio.sleep(0.1)
        sent = {
            call.args[0].transaction_id: call.kwargs["addr"]
            for call in requesthandler.pdu_send.call_args_list
        }
        assert sent == {1: peer_a, 2: peer_b}

    @pytest.mark.parametrize(
        ("framer", "request_hex"),
        [
            (FramerType.SOCKET, "000100000006010300000002"),
            (FramerType.RTU, "010300000002c40b"),
        ],
    )
    async def test_rh_udp_rest_not_joined_with_next_datagram(self, framer, request_hex):
        """A stray datagram must not corrupt the next datagram.

        A UDP datagram carries complete frames, a rest of one datagram must
        not be prefixed to the next datagram, which may come from another peer.
        """
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.UDP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            SimDevice(0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)),
            False,
            False,
            framer,
            None,
            None,
            None,
        )
        handler = server.callback_new_connection()
        handler.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        peer_a = ("192.0.2.1", 5020)
        peer_b = ("192.0.2.2", 5020)
        handler.datagram_received(b"\x00", peer_a)
        for _ in range(3):
            handler.datagram_received(bytes.fromhex(request_hex), peer_b)
        await asyncio.sleep(0.1)
        assert handler.pdu_send.call_count == 3
        for call in handler.pdu_send.call_args_list:
            assert call.kwargs["addr"] == peer_b
            assert not call.args[0].isError()
            assert call.args[0].registers == [17, 17]

    @pytest.mark.parametrize("stray", [b"\x00", bytes(range(256)) * 40])
    async def test_rh_rtu_stray_byte_before_request(self, stray):
        """Stray bytes before a request must not stop the rtu server."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.SERIAL,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            SimDevice(0, SimData(0, datatype=DataType.REGISTERS, values=[17] * 100)),
            False,
            False,
            FramerType.RTU,
            None,
            None,
            None,
        )
        handler = server.callback_new_connection()
        handler.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        for i in range(0, len(stray), 8):
            handler.data_received(stray[i : i + 8])
        for _ in range(3):
            handler.data_received(bytes.fromhex("010300000002c40b"))
        await asyncio.sleep(0.1)
        assert handler.pdu_send.call_count == 3
        for call in handler.pdu_send.call_args_list:
            assert not call.args[0].isError()
            assert call.args[0].registers == [17, 17]
        assert not handler.recv_buffer

    async def test_rh_callback_exc(
        self,
        requesthandler,
    ):
        """Test exception response contains 0x80 + fc."""
        data = bytes.fromhex("000100000006014100000002")
        assert len(data) == requesthandler.callback_data(data, None)
        await asyncio.sleep(0.1)
        response = requesthandler.pdu_send.call_args.args[0]
        assert isinstance(response, PDUexception)
        assert response.function_code == 0xC1
        assert response.exception_code == 0x01
        assert response.transaction_id == 1
        assert response.dev_id == 1

    async def test_rh_handle_request(self, requesthandler):
        """Test __init__."""
        pdu = PDUexception(0, 17, 0)
        await requesthandler.handle_request(pdu)
        pdu.build_response = mock.AsyncMock()  # type: ignore[method-assign]
        requesthandler.server.broadcast_enable = True
        pdu.dev_id = 0
        await requesthandler.handle_request(pdu)
        requesthandler.server.broadcast_enable = False
        requesthandler.server.ignore_missing_devices = True
        await requesthandler.handle_request(pdu)
        requesthandler.server.ignore_missing_devices = True
        pdu.dev_id = 21
        requesthandler.server.context.dev_ids[0] = 1
        requesthandler.server.context.devices[1] = (
            requesthandler.server.context.devices.pop(0)
        )
        await requesthandler.handle_request(pdu)

    async def test_rh_unknown_device_exception_response(self):
        """Test unknown device id is answered with GATEWAY_NO_RESPONSE."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            SimDevice(1, SimData(0, datatype=DataType.REGISTERS, values=[11] * 9)),
            False,
            False,
            FramerType.SOCKET,
            None,
            None,
            None,
        )
        conn = server.callback_new_connection()
        conn.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        assert len(data := bytes.fromhex("000100000006090300000001")) == (
            conn.callback_data(data, None)
        )
        await asyncio.sleep(0.1)
        response = conn.pdu_send.call_args.args[0]
        assert isinstance(response, PDUexception)
        assert response.exception_code == ExcCodes.GATEWAY_NO_RESPONSE
        assert response.dev_id == 9

    @pytest.mark.parametrize(("ignore", "sent"), [(False, 1), (True, 0)])
    async def test_rh_unknown_function_code_unknown_device(
        self, requesthandler, ignore, sent
    ):
        """Test ignore_missing_devices also covers an unknown function code."""
        requesthandler.server.context = SimCore(
            SimDevice(1, SimData(0, datatype=DataType.REGISTERS))
        )
        requesthandler.server.ignore_missing_devices = ignore
        requesthandler.callback_data(bytes.fromhex("000100000006096300000001"), None)
        await asyncio.sleep(0.1)
        assert requesthandler.pdu_send.call_count == sent

    async def test_rh_broadcast_never_answered(self, requesthandler):
        """Test a broadcast that fails gets no response."""
        requesthandler.server.broadcast_enable = True
        # unknown function code
        requesthandler.callback_data(bytes.fromhex("000100000006006300000001"), None)
        # exception in the datastore
        request = PDUexception(0, 17, 0)
        request.build_response = mock.AsyncMock(side_effect=RuntimeError)  # type: ignore[method-assign]
        await requesthandler.handle_request(request)
        requesthandler.pdu_send.assert_not_called()

    async def test_rh_broadcast_same_request_to_all_devices(self):
        """Test each device gets the broadcast request as it was received."""
        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            [
                SimDevice(1, SimData(0, datatype=DataType.REGISTERS, values=[11] * 9)),
                SimDevice(2, SimData(0, datatype=DataType.REGISTERS, values=[22] * 9)),
            ],
            False,
            True,
            FramerType.SOCKET,
            None,
            None,
            None,
        )
        handler = server.callback_new_connection()
        handler.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        await handler.handle_request(
            PDUreadWriteMultipleRegisters(
                True, 0, address=0, count=2, write_address=5, registers=[7, 8, 9]
            )
        )
        handler.pdu_send.assert_not_called()
        for dev_id in (1, 2):
            assert await server.async_getValues(dev_id, 3, 5, 3) == [7, 8, 9]

    async def test_rh_broadcast_continues_after_failing_device(self):
        """Test a device that raises does not keep the broadcast from the others."""

        async def fail(*_args):
            raise RuntimeError("action failed")

        server = ModbusBaseServer(
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
                source_address=("0", 0),
            ),
            [
                SimDevice(
                    1, SimData(0, datatype=DataType.REGISTERS, values=11), action=fail
                ),
                SimDevice(2, SimData(0, datatype=DataType.REGISTERS, values=22)),
            ],
            False,
            True,
            FramerType.SOCKET,
            None,
            None,
            None,
        )
        handler = server.callback_new_connection()
        handler.pdu_send = mock.Mock(return_value=True)  # type: ignore[method-assign]
        await handler.handle_request(
            PDUwriteSingleRegister(True, 0, address=0, registers=[7])
        )
        handler.pdu_send.assert_not_called()
        assert await server.async_getValues(2, 3, 0, 1) == [7]

    async def test_rh_server_send(self, requesthandler):
        """Test __init__."""
        requesthandler.server_send(None, None)
        requesthandler.server_send(PDUexception(0, 17, 0), None)

    async def test_rh_handle_request_action_raises(self, requesthandler):
        """A failing simulator action is logged, disabled and the request answered."""
        calls = 0

        async def failing_action(*_args):
            nonlocal calls
            calls += 1
            raise RuntimeError("boom")

        requesthandler.server.context = SimCore(
            SimDevice(
                1,
                SimData(0, values=17, datatype=DataType.REGISTERS),
                action=failing_action,
            )
        )
        with mock.patch("pymodbus.simulator.simruntime.Log.error") as log_error:
            for tid in (7, 8):
                await requesthandler.handle_request(
                    PDUreadHoldingRegisters(True, 1, tid, address=0, count=1)
                )
                response = requesthandler.pdu_send.call_args.args[0]
                assert response.function_code == 3
                assert response.registers == [17]
                assert (response.dev_id, response.transaction_id) == (1, tid)
        assert calls == 1
        log_error.assert_called_once()

    @pytest.mark.parametrize("ignore", [False, True])
    @pytest.mark.parametrize("framer", list(FramerType))
    @pytest.mark.parametrize(
        ("device", "dev_id"),
        [
            (1, 2),  # another device on the same line
            (0, 5),  # answered by device 0
        ],
    )
    async def test_rh_server_dev_id(self, device, dev_id, framer, ignore):
        """A request for any device id is handled and the connection survives."""
        server = ModbusTcpServer(
            SimDevice(device, SimData(0, values=7, datatype=DataType.REGISTERS)),
            framer=framer,
            address=("127.0.0.1", 0),
            ignore_missing_devices=ignore,
        )
        await server.serve_forever(background=True)
        client = AsyncModbusTcpClient(
            "127.0.0.1",
            port=server.transport.sockets[0].getsockname()[1],  # type: ignore[attr-defined]
            framer=framer,
            retries=0,
            timeout=0.5,
        )
        await client.connect()
        try:
            if device and ignore:
                with pytest.raises(ModbusException, match="No response"):
                    await client.read_holding_registers(0, device_id=dev_id)
            else:
                response = await client.read_holding_registers(0, device_id=dev_id)
                if device:
                    assert response.exception_code == ExcCodes.GATEWAY_NO_RESPONSE
                else:
                    assert response.registers == [7]
            assert client.connected
            response = await client.read_holding_registers(0, device_id=device)
            assert response.registers == [7]
        finally:
            client.close()
            await server.shutdown()
