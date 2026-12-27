"""Test transaction."""

import asyncio
import copy
import gc
from unittest import mock

import pytest

from pymodbus import FramerType
from pymodbus.client import ModbusBaseSyncClient
from pymodbus.constants import ExcCodes
from pymodbus.exceptions import ConnectionException, ModbusIOException
from pymodbus.pdu import (
    FramerAscii,
    FramerRTU,
    FramerSocket,
    PDUexception,
    PDUreadCoils,
    PDUreadHoldingRegisters,
    PDUreadInputRegisters,
)
from pymodbus.transaction.transaction import TransactionManager
from pymodbus.transport.transport import CommType


@pytest.mark.parametrize("use_port", [5098])
class TestTransaction:
    """Test the pymodbus.transaction module."""

    async def test_transaction_instance(self, use_clc):
        """Test instantiate class."""
        TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        TransactionManager(
            use_clc,
            FramerRTU(True, None),
            5,
            True,
            None,
            None,
            None,
        )

    async def test_transaction_manager_tid(self, use_clc):
        """Test next TID."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        assert transact.getNextTID() == 1
        for tid in range(2, 12):
            assert tid == transact.getNextTID()
        assert transact.getNextTID() == 12
        transact.next_tid = 64999
        assert transact.getNextTID() == 65000
        assert transact.getNextTID() == 1

    async def test_transaction_calls(self, use_clc):
        """Test dummy calls from transport."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.callback_new_connection()
        transact.callback_connected()

    async def test_transaction_sync_pdu_send(self, use_clc):
        """Test dummy calls from transport."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.is_sync = True
        transact.comm_params.handle_local_echo = True
        transact.pdu_send(PDUexception(0x10, 0x01, 7), (0, 0))
        assert transact.sent_buffer == b"\x10\x81\x07\x51\x97"

    async def test_transaction_connect(self, use_clc):
        """Test tracers in disconnect."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.trace_packet = mock.Mock()
        transact.trace_pdu = mock.Mock()
        transact.trace_connect = mock.Mock()
        transact.callback_connected()
        transact.trace_connect.assert_called_once_with(True)
        transact.trace_packet.assert_not_called()
        transact.trace_pdu.assert_not_called()

    async def test_transaction_disconnect(self, use_clc):
        """Test tracers in disconnect."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.trace_packet = mock.Mock()
        transact.trace_pdu = mock.Mock()
        transact.trace_connect = mock.Mock()
        transact.callback_disconnected(None)
        transact.trace_connect.assert_called_once_with(False)
        transact.trace_packet.assert_not_called()
        transact.trace_pdu.assert_not_called()

    async def test_transaction_disconnect_during_request(self, use_clc):
        """Test a waiting request fails at once when the connection is lost."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.comm_params.timeout_connect = 30
        transact.comm_params.reconnect_delay = 0
        transport = mock.Mock()
        transact.connection_made(transport)
        resp = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 1, address=10, count=4)
            )
        )
        await asyncio.sleep(0.1)
        assert not resp.done()
        transact.connection_lost(None)
        with pytest.raises(ConnectionException):
            await asyncio.wait_for(resp, timeout=5)
        transport.write.assert_called_once()

    @pytest.mark.parametrize("is_server", [False, True])
    async def test_transaction_disconnect_idle(self, use_clc, is_server):
        """Test asyncio logs no error when the connection is lost without a request."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            is_server,
            None,
            None,
            None,
        )
        handler = mock.Mock()
        asyncio.get_running_loop().set_exception_handler(handler)
        transact.callback_disconnected(None)
        transact.response_future = asyncio.Future()
        gc.collect()
        handler.assert_not_called()

    @pytest.mark.parametrize(
        ("test", "is_server"), [(True, False), (False, False), (True, True)]
    )
    async def test_transaction_data(self, use_clc, test, is_server):
        """Test tracers in disconnect."""
        pdu = PDUexception(0, 0xFF, 0)
        pdu.dev_id = 0
        packet = b"\x00\x03\x00\x7c\x00\x02\x04\x02"
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.is_server = is_server
        transact.framer.handleFrame = mock.Mock(return_value=(0, None))  # type: ignore[method-assign]
        transact.callback_data(packet)
        assert not transact.response_future.done()

        if test:
            transact.trace_packet = mock.Mock(return_value=packet)
            transact.framer.handleFrame.return_value = (1, pdu)
            transact.callback_data(packet)
            transact.trace_packet.assert_called_once_with(False, packet)
        else:
            transact.trace_packet = mock.Mock(return_value=packet)
            transact.trace_pdu = mock.Mock(return_value=pdu)
            transact.framer.handleFrame.return_value = (1, pdu)
            transact.callback_data(packet)
            transact.trace_packet.assert_called_with(False, packet)
            transact.trace_pdu.assert_called_once_with(False, pdu)
            assert transact.response_future.result() == pdu

    @pytest.mark.parametrize("joined", [False, True])
    async def test_transaction_skips_other_function_code(self, use_clc, joined):
        """A response with another function code is skipped, the next one is used."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transact.comm_params.timeout_connect = 0.2
        transport = mock.Mock()
        transact.connection_made(transport)
        late = PDUreadHoldingRegisters(False, 1, registers=[99])
        response = PDUreadCoils(False, 1, bits=[True] * 8)
        data = [
            transact.framer.buildFrame(late),
            transact.framer.buildFrame(response),
        ]
        if joined:
            data = [b"".join(data)]
        request = PDUreadCoils(True, 1, address=117, count=5)
        task = asyncio.create_task(transact.execute(False, request))
        await asyncio.sleep(0.05)
        for packet in data:
            transact.data_received(packet)
        resp = await task
        assert isinstance(resp, PDUreadCoils)
        assert resp.bits == response.bits
        assert not transact.recv_buffer
        transport.write.assert_called_once()

    @pytest.mark.parametrize("joined", [False, True])
    async def test_transaction_skips_invalid_response(self, use_clc, joined):
        """An invalid response is skipped, the next one is used."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transact.comm_params.timeout_connect = 0.2
        transport = mock.Mock()
        transact.connection_made(transport)
        response = PDUreadCoils(False, 1, bits=[True] * 8, transaction_id=1)
        data = [
            b"\x00\x01\x00\x00\x00\x04\x01\x01\x02\xff",  # byte count 2, but 1 byte
            transact.framer.buildFrame(response),
        ]
        if joined:
            data = [b"".join(data)]
        request = PDUreadCoils(True, 1, address=117, count=5)
        task = asyncio.create_task(transact.execute(False, request))
        await asyncio.sleep(0.05)
        for packet in data:
            transact.data_received(packet)
        resp = await task
        assert isinstance(resp, PDUreadCoils)
        assert resp.bits == response.bits
        assert not transact.recv_buffer
        transport.write.assert_called_once()

    @pytest.mark.parametrize("test", [True, False])
    async def test_transaction_data_2(self, use_clc, test):
        """Test tracers in disconnect."""
        pdu = PDUexception(0, 0xFF, 0)
        packet = b"\x00\x03\x00\x7c\x00\x02\x04\x02"
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.framer.handleFrame = mock.Mock()  # type: ignore[method-assign]
        transact.trace_packet = mock.Mock(return_value=packet)
        transact.framer.handleFrame.return_value = (1, pdu)
        if test:
            pdu.dev_id = 17
        else:
            pdu.dev_id = 0
            transact.response_future.set_result(pdu)
        transact.callback_data(packet)

    async def test_transaction_discard(self, use_clc):
        """Test next request does not get the response of a cancelled request."""
        req_org = PDUreadHoldingRegisters(True, 1, address=10, count=4)
        resp_org = PDUreadHoldingRegisters(False, 1, address=10, registers=[1, 2, 3, 4])
        resp_fc = PDUreadInputRegisters(False, 1, address=10, registers=[1, 2, 3, 4, 5])
        resp_id = PDUreadHoldingRegisters(
            False, 2, address=10, registers=[1, 2, 3, 4, 5]
        )
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transact.retries = 0
        transact.comm_params.timeout_connect = 0.5
        transport = mock.Mock()
        transact.connection_made(transport)
        resp = asyncio.create_task(transact.execute(False, req_org))
        count = 0
        while transport.write.call_count < 1 and count < 20:
            await asyncio.sleep(0.1)
            count += 1
        assert count < 20
        transact.data_received(transact.framer.buildFrame(resp_id))
        await asyncio.sleep(0.1)
        transact.data_received(transact.framer.buildFrame(resp_org))
        await asyncio.sleep(0.1)
        assert (await resp).registers == resp_org.registers

        resp = asyncio.create_task(transact.execute(False, req_org))
        count = 0
        while transport.write.call_count < 2 and count < 20:
            await asyncio.sleep(0.1)
            count += 1
        assert count < 20
        transact.data_received(transact.framer.buildFrame(resp_fc))
        await asyncio.sleep(0.1)
        transact.data_received(transact.framer.buildFrame(resp_org))
        assert (await resp).registers == resp_org.registers

    @pytest.mark.parametrize("scenario", range(11))
    async def test_transaction_execute(self, use_clc, scenario):  # noqa: C901
        """Test tracers in disconnect."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.send = mock.Mock()  # type: ignore[method-assign]
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(False, 1, bits=[True, False, True, True, False])
        transact.retries = 0
        transact.connection_made(mock.AsyncMock())
        transact.transport.write = mock.Mock()  # type: ignore[method-assign, attr-defined]
        if scenario == 0:  # transport not ok and no connect
            transact.transport = None  # type: ignore[assignment]
            with pytest.raises(ConnectionException):
                await transact.execute(False, request)
        elif scenario == 1:  # transport not ok and connect, no trace
            transact.transport = None  # type: ignore[assignment]
            transact.connect = mock.AsyncMock(return_value=1)  # type: ignore[method-assign]
            await transact.execute(True, request)
        elif scenario == 2:  # transport ok, trace and send
            transact.trace_pdu = mock.Mock(return_value=request)
            transact.trace_packet = mock.Mock(return_value=b"123")
            await transact.execute(True, request)
            transact.trace_pdu.assert_called_once_with(True, request)
            transact.trace_packet.assert_called_once_with(
                True, b"\x01\x01\x00u\x00\x05\xed\xd3"
            )
        elif scenario == 3:  # wait receive,timeout, no_responses
            transact.comm_params.timeout_connect = 0.1
            transact.connection_lost = mock.Mock()  # type: ignore[method-assign]
            with pytest.raises(ModbusIOException) as exc_info:
                await transact.execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id
        elif scenario == 4:  # wait receive,timeout, disconnect
            transact.comm_params.timeout_connect = 0.1
            transact.count_until_disconnect = -1
            transact.connection_lost = mock.Mock()  # type: ignore[method-assign]
            with pytest.raises(ModbusIOException) as exc_info:
                await transact.execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.transaction_id == request.transaction_id
            transact.connection_lost.assert_called_once()
        elif scenario == 5:  # Serial timeout, keep the connection open
            transact.comm_params.timeout_connect = 0.1
            transact.comm_params.comm_type = CommType.SERIAL
            transact.count_until_disconnect = -1
            transact.connection_lost = mock.Mock()  # type: ignore[method-assign]
            with pytest.raises(ModbusIOException) as exc_info:
                await transact.execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.transaction_id == request.transaction_id
            transact.connection_lost.assert_not_called()
        elif scenario == 6:  # wait receive,timeout, no_responses pass
            transact.comm_params.timeout_connect = 0.1
            transact.connection_lost = mock.Mock()  # type: ignore[method-assign]
            with pytest.raises(ModbusIOException):
                await transact.execute(False, request)
        elif scenario == 7:  # wait receive, cancel
            transact.comm_params.timeout_connect = 0.2
            resp = asyncio.create_task(transact.execute(False, request))
            await asyncio.sleep(0.1)
            resp.cancel()
            await asyncio.sleep(0.1)
            with pytest.raises(asyncio.CancelledError):
                await resp
            assert resp.cancelled()
        elif scenario == 8:  # response
            transact.comm_params.timeout_connect = 0.2
            resp = asyncio.create_task(transact.execute(False, request))
            await asyncio.sleep(0.1)
            transact.response_future.set_result(response)
            await asyncio.sleep(0.1)
            assert response == await resp
        elif scenario == 9:  # response wrong dev_id
            transact.comm_params.timeout_connect = 0.2
            resp = asyncio.create_task(transact.execute(False, request))
            await asyncio.sleep(0.1)
            new_resp = copy.deepcopy(response)
            new_resp.dev_id = 17
            transact.response_future.set_result(new_resp)
            await asyncio.sleep(0.1)
            with pytest.raises(ModbusIOException) as exc_info:
                await resp
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id
        else:  # if scenario == 10: # response wrong tid
            transact.comm_params.timeout_connect = 0.2
            resp = asyncio.create_task(transact.execute(False, request))
            await asyncio.sleep(0.1)
            new_resp = copy.deepcopy(response)
            new_resp.transaction_id = 17
            transact.response_future.set_result(new_resp)
            await asyncio.sleep(0.1)
            with pytest.raises(ModbusIOException) as exc_info:
                resp.result()
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id

    def _reconnect(self, transact, transport):
        """Check that a cancel closed the connection, and simulate the reconnect."""
        transport.close.assert_called_once()
        assert not transact.transport
        assert transact.reconnect_task
        transact.reconnect_task.cancel()
        transact.connection_made(transport)

    async def _cancel_send(self, transact, transport, delay_cond, pdu):
        """Create task and wait."""
        writes = transport.write.call_count
        resp = asyncio.create_task(transact.execute(False, pdu))
        delay = 0
        while transport.write.call_count == writes:
            await asyncio.sleep(0.1)
            delay += 1
        if delay_cond:
            assert delay >= 3
        else:
            assert delay <= 5
        return resp

    @pytest.mark.parametrize(
        "cases",
        ["timeout", "resend", "resend_response", "resend_cancel", "new_id", "new_fc"],
    )
    async def test_transaction_execute_cancel(self, use_clc, cases):
        """Test next request does not get the response of a cancelled request."""
        req_org = PDUreadHoldingRegisters(True, 1, address=10, count=4)
        resp_org = PDUreadHoldingRegisters(False, 1, address=10, registers=[1, 2, 3, 4])
        req_org2 = PDUreadHoldingRegisters(False, 1, address=10, count=5)
        resp_org2 = PDUreadHoldingRegisters(
            False, 1, address=10, registers=[1, 2, 3, 4, 5]
        )
        req_fc = PDUreadInputRegisters(True, 1, address=10, count=5)
        resp_fc = PDUreadInputRegisters(False, 1, address=10, registers=[1, 2, 3, 4, 5])
        req_id = PDUreadHoldingRegisters(True, 2, address=10, count=5)
        resp_id = PDUreadHoldingRegisters(
            False, 2, address=10, registers=[1, 2, 3, 4, 5]
        )
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transact.retries = 0
        transact.comm_params.timeout_connect = 0.5
        transport = mock.Mock()
        transact.connection_made(transport)
        resp = asyncio.create_task(transact.execute(False, req_org))
        await asyncio.sleep(0.1)
        resp.cancel()
        with pytest.raises(asyncio.CancelledError):
            await resp
        self._reconnect(transact, transport)
        await asyncio.sleep(0.1)
        match cases:
            case "timeout":  # resend after timeout must be without delay !
                transact.data_received(transact.framer.buildFrame(resp_org))
                await asyncio.sleep(1.0)
                resp = await self._cancel_send(transact, transport, False, req_org2)
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case "resend":  # resend within timeout, must delay until after timeout
                resp = await self._cancel_send(transact, transport, True, req_org2)
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case "resend_response":  # resend within timeout, response arrives, send
                resp = asyncio.create_task(transact.execute(False, req_org2))
                await asyncio.sleep(0.1)
                assert transport.write.call_count == 1
                transact.data_received(transact.framer.buildFrame(resp_org))
                await asyncio.sleep(0.1)
                assert transport.write.call_count == 2
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case "resend_cancel":  # cancel the waiting request, next must still wait
                resp = asyncio.create_task(transact.execute(False, req_org2))
                await asyncio.sleep(0.1)
                resp.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await resp
                resp = asyncio.create_task(transact.execute(False, req_org2))
                await asyncio.sleep(0.1)
                assert transport.write.call_count == 1
                transact.data_received(transact.framer.buildFrame(resp_org))
                await asyncio.sleep(0.1)
                assert transport.write.call_count == 2
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case "new_fc":  # send new request, No delay, after timeout resend, No delay
                resp = await self._cancel_send(transact, transport, False, req_fc)
                transact.data_received(transact.framer.buildFrame(resp_org))
                transact.data_received(transact.framer.buildFrame(resp_fc))
                assert (await resp).registers == resp_fc.registers
                await asyncio.sleep(1.0)
                resp = await self._cancel_send(transact, transport, False, req_org2)
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case (
                "new_id"
            ):  # request other device, OK, timeout, request1, NO wait, response1 OK
                await asyncio.sleep(0.1)
                resp = await self._cancel_send(transact, transport, False, req_id)
                transact.data_received(transact.framer.buildFrame(resp_org))
                transact.data_received(transact.framer.buildFrame(resp_id))
                assert (await resp).registers == resp_id.registers
                await asyncio.sleep(1.0)
                resp = await self._cancel_send(transact, transport, False, req_org2)
                transact.data_received(transact.framer.buildFrame(resp_org2))
                assert (await resp).registers == resp_org2.registers
            case _:  # pragma: no cover
                raise RuntimeError("Unhandled case.")

    @pytest.mark.parametrize(
        ("framer", "dev_id", "request_type", "response_type"),
        [
            (FramerRTU, 2, PDUreadHoldingRegisters, PDUreadHoldingRegisters),
            (FramerRTU, 1, PDUreadInputRegisters, PDUreadInputRegisters),
            (
                FramerSocket,
                1,
                PDUreadHoldingRegisters,
                PDUreadHoldingRegisters,
            ),
        ],
    )
    async def test_transaction_execute_cancel_no_wait(
        self, use_clc, framer, dev_id, request_type, response_type
    ):
        """Test no wait after a cancel for a request that cannot get its response.

        That is a request to another device, a request with another function
        code, or any request with a transaction id.
        """
        transact = TransactionManager(
            use_clc,
            framer(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transport = mock.Mock()
        transact.connection_made(transport)
        transact.comm_params.timeout_connect = 5
        resp = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 1, address=10, count=4)
            )
        )
        await asyncio.sleep(0.1)
        resp.cancel()
        with pytest.raises(asyncio.CancelledError):
            await resp
        self._reconnect(transact, transport)
        resp = asyncio.create_task(
            transact.execute(False, request_type(False, dev_id, address=10, count=5))
        )
        await asyncio.sleep(0.1)
        assert transport.write.call_count == 2
        late = PDUreadHoldingRegisters(
            False, 1, address=10, transaction_id=1, registers=[1, 2, 3, 4]
        )
        transact.data_received(transact.framer.buildFrame(late))
        response = response_type(
            False, dev_id, transaction_id=2, registers=[1, 2, 3, 4, 5]
        )
        transact.data_received(transact.framer.buildFrame(response))
        assert (await resp).registers == response.registers

    async def test_transaction_execute_cancel_waiting(self, use_clc):
        """Test cancel of a request that is not sent, does not disturb the other."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transport = mock.Mock()
        transact.connection_made(transport)
        sent = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 1, address=10, count=1)
            )
        )
        waiting = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 2, address=10, count=1)
            )
        )
        await asyncio.sleep(0.1)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        transport.close.assert_not_called()
        response = PDUreadHoldingRegisters(False, 1, address=10, registers=[7])
        transact.data_received(transact.framer.buildFrame(response))
        assert (await sent).registers == [7]
        assert transport.write.call_count == 1

    @pytest.mark.parametrize("app_call", ["none", "close", "connect"])
    async def test_transaction_execute_cancel_connection(self, use_clc, app_call):
        """Test the connection after a cancel.

        It is made again automatically, but only once if the app also calls
        connect(), and not at all if the app calls close().
        """
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        new_transport = mock.Mock()
        new_transport.is_closing.return_value = False

        async def create_connection():
            """Simulate a new connection."""
            transact.connection_made(new_transport)
            return new_transport, transact

        transact.call_create = mock.Mock(side_effect=create_connection)
        old_transport = mock.Mock()
        transact.connection_made(old_transport)
        resp = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 1, address=10, count=1)
            )
        )
        await asyncio.sleep(0.1)
        resp.cancel()
        with pytest.raises(asyncio.CancelledError):
            await resp
        old_transport.close.assert_called_once()
        if app_call == "close":
            transact.close()
        elif app_call == "connect":
            assert await transact.connect()
        await asyncio.sleep(0.5)
        if app_call == "close":
            transact.call_create.assert_not_called()
            assert not transact.transport
        else:
            transact.call_create.assert_called_once()
            assert transact.transport == new_transport
        new_transport.close.assert_not_called()

    async def test_transaction_execute_cancel_new_connection(self, use_clc):
        """Test cancel does not close a connection made after the request was sent."""
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
        )
        transact.connection_made(mock.Mock())
        resp = asyncio.create_task(
            transact.execute(
                False, PDUreadHoldingRegisters(True, 1, address=10, count=1)
            )
        )
        await asyncio.sleep(0.1)
        resp.cancel()
        transact.close()
        new_transport = mock.Mock()
        transact.is_closing = False
        transact.connection_made(new_transport)
        with pytest.raises(asyncio.CancelledError):
            await resp
        new_transport.close.assert_not_called()
        assert transact.transport == new_transport

    async def test_transaction_receiver(self, use_clc):
        """Test tracers in disconnect."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.send = mock.Mock()  # type: ignore[method-assign]
        response = PDUreadCoils(False, 0, bits=[True, False, True, True, False])
        transact.retries = 0
        transact.connection_made(mock.AsyncMock())

        data = b"\x00\x00\x00\x00\x00\x06\x00\x01\x03\x02\x00\x04"
        transact.data_received(data)
        response = await transact.response_future
        assert isinstance(response, PDUreadCoils)

    @pytest.mark.parametrize("no_resp", [False, True])
    async def test_client_protocol_execute_outside(self, use_clc, no_resp):
        """Test the transaction execute method."""
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            False,
            None,
            None,
            None,
        )
        transact.send = mock.Mock()  # type: ignore[method-assign]
        transact.comm_params.timeout_connect = 0.1
        request = PDUreadCoils(True, 1, address=117, count=5)
        transact.retries = 0
        transact.connection_made(mock.AsyncMock())
        transact.transport.write = mock.Mock()  # type: ignore[attr-defined]
        resp = asyncio.create_task(transact.execute(no_resp, request))
        await asyncio.sleep(0.2)
        data = b"\x00\x00\x12\x34\x00\x06\x01\x01\x01\x02\x00\x04"
        transact.data_received(data)
        if no_resp:
            result = await resp
            assert not result
        else:
            with pytest.raises(ModbusIOException):
                await resp


@pytest.mark.parametrize("use_port", [5098])
class TestSyncTransaction:
    """Test the pymodbus.transaction module."""

    def dummy_client(self, params):
        """Create dummy client."""

        class dummy_class(ModbusBaseSyncClient):
            """Allow creation."""

            def send(self, request: bytes, addr: tuple | None = None) -> int:
                """Send request."""
                return 0

            def recv(self, size: int | None) -> bytes:
                """Receive request."""
                return b""

        return dummy_class(
            FramerType.SOCKET,
            5,
            params,
            None,
            None,
            None,
        )

    def test_sync_transaction_instance(self, use_clc):
        """Test instantiate class."""
        client = self.dummy_client(use_clc)
        TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        TransactionManager(
            use_clc,
            FramerRTU(True, None),
            5,
            True,
            None,
            None,
            None,
            sync_client=client,
        )

    @pytest.mark.parametrize("scenario", range(11))
    async def test_sync_transaction_execute(self, use_clc, scenario):  # noqa: C901
        """Test tracers in disconnect."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.send = mock.Mock()  # type: ignore[method-assign]
        transact.sync_client.connect = mock.Mock(return_value=True)
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        transact.retries = 0
        if scenario == 0:  # transport not ok and no connect
            transact.transport = None  # type: ignore[assignment]
            transact.sync_client.connect = mock.Mock(return_value=False)
            with pytest.raises(ConnectionException):
                transact.sync_execute(False, request)
        elif scenario == 1:  # transport not ok and connect, no trace
            transact.transport = None  # type: ignore[assignment]
            transact.sync_client.connect = mock.Mock(return_value=True)
            transact.sync_execute(True, request)
        elif scenario == 2:  # transport ok, trace and send
            transact.trace_pdu = mock.Mock(return_value=request)
            transact.trace_packet = mock.Mock(return_value=b"123")
            transact.sync_execute(True, request)
            transact.trace_pdu.assert_called_once_with(True, request)
            transact.trace_packet.assert_called_once_with(
                True, b"\x01\x01\x00u\x00\x05\xed\xd3"
            )
        elif scenario == 3:  # wait receive,timeout, no_responses
            transact.comm_params.timeout_connect = 0.1
            with pytest.raises(ModbusIOException) as exc_info:
                transact.sync_execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id
        elif scenario == 4:  # wait receive,timeout, disconnect
            transact.comm_params.timeout_connect = 0.1
            transact.count_until_disconnect = -1
            with pytest.raises(ModbusIOException) as exc_info:
                transact.sync_execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.transaction_id == request.transaction_id
        elif scenario == 5:  # wait receive,timeout, disconnect
            transact.comm_params.timeout_connect = 0.1
            transact.comm_params.comm_type = CommType.SERIAL
            transact.count_until_disconnect = -1
            with pytest.raises(ModbusIOException) as exc_info:
                transact.sync_execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.transaction_id == request.transaction_id
        elif scenario == 6:  # wait receive,timeout, no_responses pass
            transact.comm_params.timeout_connect = 0.1
            with pytest.raises(ModbusIOException):
                transact.sync_execute(False, request)
        elif scenario == 7:  # response
            transact.transport = 1  # type: ignore[assignment]
            resp_bytes = transact.framer.buildFrame(response)
            transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
            transact.sync_client.send = mock.Mock()
            transact.comm_params.timeout_connect = 0.2
            resp = transact.sync_execute(False, request)
            assert response.bits == resp.bits
        elif scenario == 8:  # response wrong dev_id
            transact.transport = 1  # type: ignore[assignment]
            pdu = copy.deepcopy(response)
            pdu.dev_id = 17
            transact.sync_get_response = mock.Mock(return_value=pdu)  # type: ignore[method-assign]
            transact.pdu_send = mock.Mock()  # type: ignore[method-assign]
            transact.comm_params.timeout_connect = 0.2
            with pytest.raises(ModbusIOException) as exc_info:
                transact.sync_execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id
        elif scenario == 9:  # response wrong tid
            transact.transport = 1  # type: ignore[assignment]
            pdu = copy.deepcopy(response)
            pdu.transaction_id = 17
            transact.sync_get_response = mock.Mock(return_value=pdu)  # type: ignore[method-assign]
            transact.pdu_send = mock.Mock()  # type: ignore[method-assign]
            transact.comm_params.timeout_connect = 0.2
            with pytest.raises(ModbusIOException) as exc_info:
                transact.sync_execute(False, request)
            assert exc_info.value.fcode == request.function_code + 0x80
            assert exc_info.value.dev_id == request.dev_id
            assert exc_info.value.transaction_id == request.transaction_id
        else:  # if scenario == 10 # pdu_send from client
            transact.transport = 1  # type: ignore[assignment]
            transact.is_server = True
            resp_bytes = transact.framer.buildFrame(response)
            transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
            transact.sync_client.send = mock.Mock()
            transact.comm_params.timeout_connect = 0.2
            transact.pdu_send(response)

    def test_sync_transaction_receiver(self, use_clc):
        """Test tracers in disconnect."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        transact.sync_client.send = mock.Mock()
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        resp_bytes = transact.framer.buildFrame(response)
        transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
        transact.sync_client.send = mock.Mock()
        transact.comm_params.timeout_connect = 0.2
        resp = transact.sync_execute(False, request)
        assert response.bits == resp.bits

    def test_sync_execute_resets_count_until_disconnect(self, use_clc):
        """Successful sync response must reset the disconnect counter like async."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        transact.count_until_disconnect = 1
        resp_bytes = transact.framer.buildFrame(response)
        transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
        transact.sync_client.send = mock.Mock()
        transact.comm_params.timeout_connect = 0.2
        resp = transact.sync_execute(False, request)
        assert response.bits == resp.bits
        assert transact.count_until_disconnect == transact.max_until_disconnect

    @pytest.mark.parametrize("joined", [False, True])
    def test_sync_execute_skips_other_function_code(self, use_clc, joined):
        """A response with another function code is skipped, like async."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        transact.sync_client.send = mock.Mock()
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        transact.comm_params.timeout_connect = 0.2
        late = PDUreadHoldingRegisters(False, 1, registers=[99])
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        data = [
            transact.framer.buildFrame(late),
            transact.framer.buildFrame(response),
        ]
        if joined:
            data = [b"".join(data)]
        transact.sync_client.recv = mock.Mock(side_effect=[*data, b""])
        request = PDUreadCoils(True, 1, address=117, count=5)
        resp = transact.sync_execute(False, request)
        assert isinstance(resp, PDUreadCoils)
        assert response.bits == resp.bits

    @pytest.mark.parametrize("joined", [False, True])
    def test_sync_execute_skips_invalid_response(self, use_clc, joined):
        """An invalid response is skipped, like async."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerSocket(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        transact.sync_client.send = mock.Mock()
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        transact.comm_params.timeout_connect = 0.2
        response = PDUreadCoils(False, 1, bits=[True] * 8, transaction_id=1)
        data = [
            b"\x00\x01\x00\x00\x00\x04\x01\x01\x02\xff",  # byte count 2, but 1 byte
            transact.framer.buildFrame(response),
        ]
        if joined:
            data = [b"".join(data)]
        transact.sync_client.recv = mock.Mock(side_effect=[*data, b""])
        request = PDUreadCoils(True, 1, address=117, count=5)
        resp = transact.sync_execute(False, request)
        assert isinstance(resp, PDUreadCoils)
        assert response.bits == resp.bits

    @pytest.mark.parametrize("no_resp", [False, True])
    def test_sync_client_protocol_execute_outside(self, use_clc, no_resp):
        """Test the transaction execute method."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        resp_bytes = transact.framer.buildFrame(response)
        transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
        transact.sync_client.send = mock.Mock()
        result = transact.sync_execute(no_resp, request)
        if no_resp:
            assert not result
        else:
            assert not result.isError()
            assert isinstance(response, PDUreadCoils)

    def test_sync_client_protocol_execute_no_pdu(self, use_clc):
        """Test the transaction execute method."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        request = PDUreadCoils(True, 1, address=117, count=5)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        resp_bytes = transact.framer.buildFrame(response)[:-1]
        transact.sync_client.recv = mock.Mock(side_effect=[resp_bytes, b""])
        transact.sync_client.send = mock.Mock()
        with pytest.raises(ModbusIOException):
            transact.sync_execute(False, request)

    def test_transaction_sync_id0(self, use_clc):
        """Test id 0 in sync."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        transact.sync_client.send = mock.Mock()
        transact.retries = 0
        transact.transport = 1  # type: ignore[assignment]
        response = PDUreadCoils(
            False,
            2,
            bits=[True, False, True, True, False, False, False, False],
        )
        resp_bytes = transact.framer.buildFrame(response)
        transact.sync_client.recv = mock.Mock()
        transact.sync_client.recv.side_effect = [resp_bytes, None]
        transact.sync_client.send = mock.Mock()
        transact.comm_params.timeout_connect = 0.2
        request = PDUreadCoils(True, 1, address=117, count=5)
        with pytest.raises(ModbusIOException):
            transact.sync_execute(False, request)
        response = PDUreadCoils(
            False,
            1,
            bits=[True, False, True, True, False, False, False, False],
        )
        resp_bytes = transact.framer.buildFrame(response)
        transact.sync_client.recv = mock.Mock(return_value=resp_bytes)
        resp = transact.sync_execute(False, request)
        assert not resp.isError()

    @pytest.mark.parametrize("framer", [FramerRTU, FramerAscii])
    @pytest.mark.parametrize(
        "response",
        [
            PDUreadCoils(False, 2, bits=[True] * 8),
            PDUexception(2, 1, ExcCodes.ILLEGAL_ADDRESS),
        ],
    )
    def test_sync_execute_request_id0(self, use_clc, framer, response):
        """Test a request to device id 0 accepts the response of any device."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            framer(False, None),
            0,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.sync_client.connect = mock.Mock(return_value=True)
        transact.sync_client.send = mock.Mock()
        transact.sync_client.recv = mock.Mock(
            return_value=transact.framer.buildFrame(response)
        )
        transact.transport = 1  # type: ignore[assignment]
        resp = transact.sync_execute(False, PDUreadCoils(True, 0, address=1, count=8))
        assert resp.dev_id == 2
        assert str(resp) == str(response)

    def test_transaction_sync_get_response(self, use_clc):
        """Test id 0 in sync."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        client.recv = mock.Mock()  # type: ignore[method-assign]
        request = transact.framer.buildFrame(
            PDUreadCoils(True, 1, address=117, count=5)
        )
        response = transact.framer.buildFrame(PDUreadCoils(False, 1, bits=[True] * 8))
        transact.sent_buffer = request
        client.recv.side_effect = [request, response]
        pdu = transact.sync_get_response(1, 0)
        assert isinstance(pdu, PDUreadCoils)
        transact.sent_buffer = request
        client.recv.side_effect = [request[:3], request[3:], response]
        pdu = transact.sync_get_response(1, 0)
        assert isinstance(pdu, PDUreadCoils)
        transact.sent_buffer = request
        client.recv.side_effect = [response]
        pdu = transact.sync_get_response(1, 0)
        assert isinstance(pdu, PDUreadCoils)

    def test_transaction_sync_get_response_garbage_timeout(self, use_clc):
        """Test continuous invalid input cannot bypass the response timeout."""
        client = self.dummy_client(use_clc)
        transact = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            5,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        transact.comm_params.timeout_connect = 0.01
        client.recv = mock.Mock(return_value=b" Busy ")  # type: ignore[method-assign]

        with (
            mock.patch(
                "pymodbus.transaction.transaction.monotonic",
                side_effect=[0.0, 0.02],
            ),
            pytest.raises(asyncio.exceptions.TimeoutError),
        ):
            transact.sync_get_response(1, 0)

        client.recv.assert_called_once_with(None)
