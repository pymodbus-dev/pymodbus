"""Test optional serial transaction spacing."""

import asyncio
import math
from itertools import pairwise
from time import perf_counter, sleep
from unittest import mock

import pytest
import pytest_asyncio

import pymodbus.transaction.transaction as transaction_module
from pymodbus.client import AsyncModbusSerialClient, ModbusSerialClient
from pymodbus.constants import ModbusException, ModbusIOException
from pymodbus.pdu import FramerRTU, PDUreadCoils
from pymodbus.transaction.transaction import TransactionManager
from pymodbus.transport.transport import CommType


@pytest.mark.usefixtures("use_clc")
@pytest.mark.parametrize("use_port", [5098])
@pytest.mark.parametrize("use_comm_type", [CommType.SERIAL])
class TestInterRequestDelay:
    """Exercise real transactions with mocked serial I/O."""

    @pytest_asyncio.fixture(
        name="transact", params=[False, True], ids=["async", "sync"]
    )
    async def transaction(self, request, use_clc):
        """Use the existing communication fixture for both transaction paths."""
        use_clc.inter_request_delay = 0.02
        use_clc.timeout_connect = 0.05
        client = mock.Mock() if request.param else None
        manager = TransactionManager(
            use_clc,
            FramerRTU(False, None),
            0,
            False,
            None,
            None,
            None,
            sync_client=client,
        )
        manager.connection_made(mock.Mock())
        yield manager
        manager.close()

    @pytest.fixture(name="wire")
    def serial_output(self, transact):
        """Observe bytes sent without replacing transaction methods."""
        return (
            transact.sync_client.send if transact.is_sync else transact.transport.write
        )

    async def execute(self, transact, no_response=False, dev_id=1):
        """Send one request through the selected transaction implementation."""
        request = PDUreadCoils(True, dev_id, address=0, count=1)
        if transact.is_sync:
            return transact.sync_execute(no_response, request)
        return await transact.execute(no_response, request)

    @pytest.mark.parametrize("delay", [0.0, 0.02])
    async def test_completion_spacing(self, transact, wire, delay):
        """Measure the interval from response completion, not request start."""
        transact.comm_params.inter_request_delay = delay
        # Leave scheduling margin for the response scheduled after 30 ms.
        transact.comm_params.timeout_connect = 0.5
        starts, completions = [], []
        response = transact.framer.buildFrame(PDUreadCoils(False, 1, bits=[True]))

        def receive():
            completions.append(perf_counter())
            transact.data_received(response)

        def send(*_args, **_kwargs):
            starts.append(perf_counter())
            if not transact.is_sync:
                asyncio.get_running_loop().call_later(0.03, receive)

        def read(_size):
            sleep(0.03)
            completions.append(perf_counter())
            return response

        wire.side_effect = send
        if transact.is_sync:
            transact.sync_client.recv.side_effect = read
        for _ in range(2):
            result = await self.execute(transact)
            assert result.bits[0]
        assert len(starts) == len(completions) == 2
        assert starts[1] - completions[0] >= delay - 0.001
        assert (not transact._last_device_end) == (delay == 0.0)

    async def test_next_call_after_timeout(self, transact, wire):
        """The next call waits from the end of the final failed attempt."""
        transact.retries = 1
        starts = []
        wire.side_effect = lambda *_args, **_kwargs: starts.append(perf_counter())
        if transact.is_sync:
            transact.sync_client.recv.return_value = b""
        with pytest.raises(ModbusIOException):
            await self.execute(transact)
        assert len(starts) == 2
        end = transact._last_device_end[1]
        await self.execute(transact, True)
        assert starts[2] - end >= transact.comm_params.inter_request_delay - 0.001

    @pytest.mark.parametrize(
        "client_class", [ModbusSerialClient, AsyncModbusSerialClient]
    )
    @pytest.mark.parametrize("delay", [-1.0, math.nan, math.inf, 3600.1])
    async def test_invalid_serial_delay(self, client_class, delay):
        """Reject delay values that cannot define a finite nonnegative interval."""
        with pytest.raises(ValueError, match="inter_request_delay"):
            client_class("test", inter_request_delay=delay)

    @pytest.mark.parametrize(
        "client_class", [ModbusSerialClient, AsyncModbusSerialClient]
    )
    async def test_serial_option_forwarding(self, client_class):
        """Both public clients default to zero and forward explicit delays."""
        for kwargs, expected in (
            ({}, 0.0),
            ({"inter_request_delay": 0.02}, 0.02),
            ({"inter_request_delay": 3600.0}, 3600.0),
        ):
            client = client_class("test", **kwargs)
            try:
                transact = (
                    client.transaction
                    if isinstance(client, ModbusSerialClient)
                    else client.ctx
                )
                assert transact.comm_params.inter_request_delay == expected
            finally:
                client.close()

    @pytest.mark.parametrize("transact", [False], indirect=True)
    async def test_async_same_device_callers(self, transact, wire):
        """Queued requests to the same slave preserve the delay interval."""
        starts = []
        wire.side_effect = lambda *_args, **_kwargs: starts.append(perf_counter())
        await self.execute(transact, True)
        await asyncio.wait_for(
            asyncio.gather(self.execute(transact, True), self.execute(transact, True)),
            timeout=2,
        )
        assert len(starts) == 3
        assert all(later - earlier >= 0.019 for earlier, later in pairwise(starts))

    @pytest.mark.parametrize("dev_id", [0, 1])
    async def test_first_contact(self, transact, wire, dev_id):
        """An empty history never delays the first send, even at clock zero."""
        with mock.patch.object(transaction_module, "perf_counter", return_value=0.0):
            assert transact._remaining_delay(dev_id) == 0.0
            await self.execute(transact, True, dev_id)
            wire.assert_called_once()
            assert transact._remaining_delay(1) == pytest.approx(0.02)
            assert transact._remaining_delay(2) == (0.0 if dev_id else 0.02)
            assert 0 not in transact._last_device_end

    async def test_broadcast_spacing(self, transact, wire):
        """A broadcast waits for a unicast and delays first contact with another ID."""
        starts = []
        wire.side_effect = lambda *_args, **_kwargs: starts.append(perf_counter())
        for dev_id in (1, 0, 2):
            await self.execute(transact, True, dev_id)
        assert len(starts) == 3
        assert all(later - earlier >= 0.019 for earlier, later in pairwise(starts))

    async def test_device_intervals_and_broadcasts(self, transact):
        """Other devices retain independent deadlines; broadcasts affect all."""
        with mock.patch.object(transaction_module, "perf_counter", return_value=100.0):
            await self.execute(transact, True, 1)
            assert transact._remaining_delay(1) == pytest.approx(0.02)
            assert transact._remaining_delay(2) == 0.0
            assert transact._remaining_delay(0) == pytest.approx(0.02)
        with mock.patch.object(transaction_module, "perf_counter", return_value=100.01):
            await self.execute(transact, True, 2)
            assert transact._remaining_delay(1) == pytest.approx(0.01)
            assert transact._remaining_delay(2) == pytest.approx(0.02)
            assert transact._remaining_delay(0) == pytest.approx(0.02)
        with mock.patch.object(transaction_module, "perf_counter", return_value=100.04):
            await self.execute(transact, True, 0)
            assert (
                transact._last_device_end[1] == transact._last_device_end[2] == 100.04
            )
            assert transact._remaining_delay(1) == pytest.approx(0.02)
            assert transact._remaining_delay(3) == pytest.approx(0.02)
            assert transact._remaining_delay(255) == pytest.approx(0.02)

        assert 0 not in transact._last_device_end
        with mock.patch.object(transaction_module, "perf_counter", return_value=100.07):
            assert transact._remaining_delay(3) == 0.0

    @pytest.mark.parametrize("transact", [False], indirect=True)
    async def test_other_device_during_delay(self, transact, wire):
        """Waiting before a new request leaves the line free for another ID."""
        sent = []
        wire.side_effect = lambda data: sent.append(data[0])
        transact.comm_params.inter_request_delay = 60
        await self.execute(transact, True)
        end = transact._last_device_end[1]
        pending = asyncio.create_task(self.execute(transact, True))
        try:
            await asyncio.sleep(0)
            await asyncio.wait_for(self.execute(transact, True, 2), timeout=2)
            assert sent == [1, 2]
        finally:
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
        assert transact._last_device_end[1] == end

    @pytest.mark.parametrize("transact", [False], indirect=True)
    async def test_close_during_delay(self, transact, wire):
        """A client closed before the delay expires cannot send again."""
        await self.execute(transact, True)
        pending = asyncio.create_task(self.execute(transact, True))
        await asyncio.sleep(0)
        transact.close()
        with pytest.raises(ModbusException, match="Client was closed"):
            await pending
        wire.assert_called_once()

    @pytest.mark.parametrize("transact", [False], indirect=True)
    @pytest.mark.parametrize("delay", [0.0, 0.02])
    async def test_preserves_retry_order(self, transact, wire, delay):
        """Automatic retries stay part of the same transaction."""
        transact.comm_params.inter_request_delay = delay
        transact.retries = 1
        sent = []
        wire.side_effect = lambda data: sent.append(data[0])
        first = asyncio.create_task(self.execute(transact))
        await asyncio.sleep(0)
        await self.execute(transact, True, 2)
        with pytest.raises(ModbusIOException):
            await first
        assert sent == [1, 1, 2]
