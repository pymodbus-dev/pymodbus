"""Collection of transaction based abstractions."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager, nullcontext
from threading import RLock
from time import monotonic, perf_counter, sleep
from typing import Any

from ..exceptions import ConnectionException, ModbusIOException
from ..logging import Log
from ..pdu import FramerBase, ModbusPdu
from ..transport.transport import CommParams, CommType, ModbusProtocol


class TransactionManager(ModbusProtocol):  # pylint: disable=too-many-instance-attributes
    """Transaction manager.

    This is the central class of the library, providing a separation between API and communication:
    - clients/servers calls the manager to execute requests/responses
    - transport/framer/pdu is by the manager to communicate with the devices

    Transaction manager handles:
    - Execution of requests (client), with retries and locking
    - Sending of responses (server), with retries
    - Connection management (on top of what transport offers)
    - No response (temporarily) from a device

    Transaction manager offers:
    - a simple execute interface for requests (client)
    - a simple send interface for responses (server)
    - external trace methods tracing outgoing/incoming packets/PDUs (byte stream)
    """

    def __init__(
        self,
        params: CommParams,
        framer: FramerBase,
        retries: int,
        is_server: bool,
        trace_packet: Callable[[bool, bytes], bytes] | None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None,
        trace_connect: Callable[[bool], None] | None,
        sync_client: Any = None,
    ) -> None:
        """Initialize an instance of the ModbusTransactionManager."""
        self.is_sync = bool(sync_client)
        super().__init__(params, is_server, is_sync=self.is_sync)
        self.max_buffer_size = framer.MAX_SIZE
        self.framer = framer
        self.retries = retries
        self._last_device_end: dict[int, float] = {}
        self._last_broadcast_end: float | None = None
        self.next_tid: int = 0
        self.request_dev_id: int = 0
        self.request_transaction_id: int = 0
        self.request_function_code: int = 0
        self.trace_packet = trace_packet or self.dummy_trace_packet
        self.trace_pdu = trace_pdu or self.dummy_trace_pdu
        self.trace_connect = trace_connect or self.dummy_trace_connect
        self.max_until_disconnect = self.count_until_disconnect = retries + 3
        if sync_client:
            self.sync_client = sync_client
            self._sync_lock = RLock()
            self.low_level_send = self.sync_client.send
        else:
            self._lock = asyncio.Lock()
            self.low_level_send = self.send
            self.response_future: asyncio.Future[ModbusPdu] = asyncio.Future()
            self.cancelled_requests: dict[
                tuple[int, int], tuple[asyncio.Future[ModbusPdu], float]
            ] = {}
            self.last_pdu: ModbusPdu | None = None
            self.last_addr: tuple[Any, ...] | None = None

    def dummy_trace_packet(self, sending: bool, data: bytes) -> bytes:
        """Do dummy trace."""
        _ = sending
        return data

    def dummy_trace_pdu(self, sending: bool, pdu: ModbusPdu) -> ModbusPdu:
        """Do dummy trace."""
        _ = sending
        return pdu

    def dummy_trace_connect(self, connect: bool) -> None:
        """Do dummy trace."""
        _ = connect

    def _next_pdu(
        self, data: bytes, dev_id: int, tid: int
    ) -> tuple[int, ModbusPdu | None]:
        """Return next PDU, invalid responses and other function codes are skipped."""
        used_len = 0
        while used_len < len(data):
            try:
                frame_len, pdu = self.framer.handleFrame(
                    self.trace_packet(False, data[used_len:]), dev_id, tid
                )
            except ModbusIOException as exc:
                # raised for an unknown function code or a wrong length
                if self.is_server:
                    raise
                Log.error(f"ERROR: received an invalid response: {exc}, Skipping.")
                used_len += exc.used_len
                continue
            used_len += frame_len
            if not pdu:
                break
            response = self.trace_pdu(False, pdu)
            if (
                not self.request_function_code
                or (pdu.function_code & 0x7F) == self.request_function_code
            ):
                return used_len, response
            Log.error(
                f"ERROR: request ask for fc={self.request_function_code} but got fc={pdu.function_code}, Skipping."
            )
        return used_len, None

    def sync_get_response(self, dev_id: int, tid: int) -> ModbusPdu:
        """Receive until PDU is correct or timeout."""
        databuffer = b""
        deadline = monotonic() + self.comm_params.timeout_connect
        while True:
            if not (data := self.sync_client.recv(None)):
                raise asyncio.exceptions.TimeoutError()

            if self.sent_buffer:
                if data.startswith(self.sent_buffer):
                    Log.debug(
                        "sync recv skipping (local_echo): {}",
                        self.sent_buffer,
                        ":hex",
                    )
                    data = data[len(self.sent_buffer) :]
                    self.sent_buffer = b""
                elif self.sent_buffer.startswith(data):
                    Log.debug(
                        "sync recv skipping (partial local_echo): {}", data, ":hex"
                    )
                    self.sent_buffer = self.sent_buffer[len(data) :]
                    continue
                else:
                    Log.debug("did not sync receive local echo: {}", data, ":hex")
                    self.sent_buffer = b""
                if not data:
                    continue

            databuffer += data
            used_len, pdu = self._next_pdu(databuffer, dev_id, tid)
            databuffer = databuffer[used_len:]
            if pdu:
                return pdu
            if monotonic() >= deadline:
                raise asyncio.exceptions.TimeoutError()

    @staticmethod
    def _io_exception_from_request(
        message: str, request: ModbusPdu
    ) -> ModbusIOException:
        """Build ModbusIOException from an outstanding request."""
        return ModbusIOException(
            message,
            function_code=request.function_code,
            transaction_id=request.transaction_id,
            dev_id=request.dev_id,
        )

    def set_max_no_responses(self, max_count: int) -> None:
        """Set limit for aborted requests, requests already aborted still count."""
        self.count_until_disconnect += max_count - self.max_until_disconnect
        self.max_until_disconnect = max_count

    def _remaining_delay(self, dev_id: int) -> float:
        """Return the remaining idle time for this device or for a broadcast."""
        if dev_id:
            last_end = self._last_device_end.get(dev_id, self._last_broadcast_end)
        else:
            last_end = max(
                self._last_device_end.values(), default=self._last_broadcast_end
            )
        if last_end is None:
            return 0.0
        return max(
            0.0, self.comm_params.inter_request_delay - (perf_counter() - last_end)
        )

    def _record_request_end(self, dev_id: int) -> None:
        """Record the completion time, superseding all devices on a broadcast."""
        if self.comm_params.inter_request_delay:
            if dev_id:
                self._last_device_end[dev_id] = perf_counter()
            else:
                self._last_device_end.clear()
                self._last_broadcast_end = perf_counter()

    @asynccontextmanager
    async def _request_lock(self, dev_id: int) -> AsyncIterator[None]:
        """Hold the serial line for one attempt, never for the idle interval."""
        while True:
            async with self._lock:
                if self.is_closing or not (delay := self._remaining_delay(dev_id)):
                    yield
                    return
            # A queued request or a broadcast can change the deadline as we sleep.
            await asyncio.sleep(delay)

    def _no_response(self, request: ModbusPdu) -> ModbusIOException:
        """Count a request that got no response, and build the exception to raise."""
        if self.count_until_disconnect < 0:
            if self.comm_params.comm_type != CommType.SERIAL:
                self.connection_lost(asyncio.TimeoutError("Server not responding"))
            return self._io_exception_from_request(
                "ERROR: No response received of the last requests (default: retries+3), CLOSING CONNECTION.",
                request,
            )
        self.count_until_disconnect -= 1
        txt = f"No response received after {self.retries} retries, continue with next request"
        Log.error(txt)
        return self._io_exception_from_request(txt, request)

    def sync_execute(self, no_response_expected: bool, request: ModbusPdu) -> ModbusPdu:
        """Execute requests asynchronously.

        REMARK: this method is identical to execute, apart from the lock and sync_receive.
                any changes in either method MUST be mirrored !!!
        """
        if not self.sync_client.connect():
            raise ConnectionException(
                "Client cannot connect (automatic retry continuing) !!"
            )
        with self._sync_lock:
            request.transaction_id = self.getNextTID()
            count_retries = 0
            while count_retries <= self.retries:
                if self.comm_params.inter_request_delay and (
                    delay := self._remaining_delay(request.dev_id)
                ):
                    sleep(delay)
                self.pdu_send(request)
                if no_response_expected:
                    self._record_request_end(request.dev_id)
                    return None  # type: ignore[return-value]
                try:
                    response = self.sync_get_response(
                        request.dev_id, request.transaction_id
                    )
                    self.count_until_disconnect = self.max_until_disconnect
                    if request.dev_id and response.dev_id != request.dev_id:
                        raise self._io_exception_from_request(
                            f"ERROR: request uses device id={request.dev_id} but received {response.dev_id}.",
                            request,
                        )
                    if response.transaction_id != request.transaction_id:
                        raise self._io_exception_from_request(
                            f"ERROR: request uses transaction id={request.transaction_id} but received {response.transaction_id}.",
                            request,
                        )
                    return response
                except asyncio.exceptions.TimeoutError:
                    count_retries += 1
                finally:
                    self._record_request_end(request.dev_id)
            raise self._no_response(request)

    async def _connect_if_needed(self) -> None:
        """Connect if there is no transport."""
        if not self.transport:
            Log.warning("Not connected, trying to connect!")
            if not await self.connect():
                raise ConnectionException(
                    "Client cannot connect (automatic retry continuing) !!"
                )

    async def execute(
        self, no_response_expected: bool, request: ModbusPdu
    ) -> ModbusPdu:
        """Execute requests asynchronously.

        REMARK: this method is identical to sync_execute, apart from the lock, try/except,
                the wait after a cancel and the check for close() (pdu_send raises in
                sync_execute). any changes in either method MUST be mirrored !!!
        """
        await self._connect_if_needed()
        if self.comm_params.inter_request_delay:
            return await self._execute(no_response_expected, request)
        # Preserve the original lock across all retries when pacing is disabled.
        async with self._lock:
            return await self._execute(no_response_expected, request)

    async def _wait_for_late_response(self, cancel_key: tuple[int, int]) -> None:
        """Drain a cancelled request before sending the same device/function pair."""
        if cancelled := self.cancelled_requests.pop(cancel_key, None):
            late_response, until = cancelled
            await asyncio.wait([late_response], timeout=until - monotonic())

    async def _execute(
        self, no_response_expected: bool, request: ModbusPdu
    ) -> ModbusPdu:
        """Run the retry loop with either the transaction or each attempt locked."""
        count_retries = 0
        first_attempt = True
        while count_retries <= self.retries:
            lock = (
                self._request_lock(request.dev_id)
                if self.comm_params.inter_request_delay
                else nullcontext()
            )
            async with lock:
                if first_attempt:
                    request.transaction_id = self.getNextTID()
                    first_attempt = False
                cancel_key = (request.dev_id, request.function_code)
                await self._wait_for_late_response(cancel_key)
                if self.is_closing:
                    raise ConnectionException("Client was closed, request stopped")
                self.recv_buffer = b""
                self.response_future = asyncio.Future()
                self.pdu_send(request)
                if no_response_expected:
                    self._record_request_end(request.dev_id)
                    return None  # type: ignore[return-value]
                try:
                    response: ModbusPdu = await asyncio.wait_for(
                        self.response_future, timeout=self.comm_params.timeout_connect
                    )
                    self.count_until_disconnect = self.max_until_disconnect
                    if (request.dev_id and response.dev_id != request.dev_id) or (
                        response.function_code & 0x7F
                    ) != request.function_code:
                        Log.error(
                            f"ERROR: request ask for id/fc={request.dev_id}/{request.function_code}  but got {response.dev_id}/{response.function_code}, Skipping."
                        )
                        continue
                    if (
                        response.transaction_id
                        and response.transaction_id != request.transaction_id
                    ):
                        raise self._io_exception_from_request(
                            f"ERROR: request uses transaction id={request.transaction_id} but received {response.transaction_id}.",
                            request,
                        )
                    return response
                except asyncio.exceptions.TimeoutError:
                    count_retries += 1
                except asyncio.exceptions.CancelledError:
                    # RTU/ASCII responses carry no transaction id, so the next
                    # request to this device with this function code first
                    # waits for the response to this one. A response from
                    # another device or with another function code is skipped,
                    # so other requests are not delayed.
                    if not request.transaction_id:
                        self.response_future = asyncio.Future()
                        self.cancelled_requests[cancel_key] = (
                            self.response_future,
                            monotonic() + self.comm_params.timeout_connect,
                        )
                    raise
                finally:
                    self._record_request_end(request.dev_id)
        raise self._no_response(request)

    def pdu_send(self, pdu: ModbusPdu, addr: tuple[Any, ...] | None = None) -> None:
        """Build byte stream and send."""
        if not self.is_server:
            self.request_dev_id = pdu.dev_id
            self.request_transaction_id = pdu.transaction_id
            self.request_function_code = pdu.function_code
        packet = self.framer.buildFrame(self.trace_pdu(True, pdu))
        if self.is_sync and self.comm_params.handle_local_echo:
            self.sent_buffer = packet
        self.low_level_send(self.trace_packet(True, packet), addr=addr)

    def callback_new_connection(self) -> ModbusProtocol:
        """Call when listener receive new connection request."""
        return self

    def callback_connected(self) -> None:
        """Call when connection is successful."""
        self.count_until_disconnect = self.max_until_disconnect
        self.next_tid = 0
        self.trace_connect(True)

    def callback_disconnected(self, exc: Exception | None) -> None:
        """Call when connection is lost."""
        self.trace_connect(False)
        if self.is_server or self.is_sync or self.response_future.done():
            return
        self.response_future.set_exception(
            ConnectionException("Connection lost before a response was received")
        )
        # Mark as retrieved, asyncio logs an error if no request is waiting.
        self.response_future.exception()

    def callback_data(self, data: bytes, addr: tuple[Any, ...] | None = None) -> int:
        """Handle received data."""
        self.last_pdu = self.last_addr = None
        used_len, pdu = self._next_pdu(
            data, self.request_dev_id, self.request_transaction_id
        )
        if pdu:
            self.last_pdu = pdu
            self.last_addr = addr
            if not self.is_server:
                if (
                    not self.response_future
                    or self.response_future.done()
                    or self.response_future.cancelled()
                ):
                    Log.warning(
                        "ERROR: received pdu without a corresponding request, IGNORING"
                    )
                else:
                    self.response_future.set_result(self.last_pdu)
        return used_len

    def getNextTID(self) -> int:
        """Retrieve the next transaction identifier."""
        self.next_tid = self.framer.next_transaction_id(self.next_tid)
        return self.next_tid
