"""Implementation of a Threaded Modbus Server."""

from __future__ import annotations

import asyncio
import traceback
from collections.abc import Callable
from copy import copy
from functools import partial
from time import monotonic
from typing import TYPE_CHECKING, Any, cast

from ..constants import ExcCodes
from ..exceptions import ModbusIOException, NoSuchIdException
from ..logging import Log
from ..pdu import (
    ModbusPdu,
    PDUclearCounters,
    PDUexception,
    PDUgetCommEventCounter,
    PDUrestartCommunicationsOption,
)
from ..pdu.device import RemoteSendEvent
from ..transaction.transaction import TransactionManager
from ..transport.transport import CommParams


if TYPE_CHECKING:
    from .base import ModbusBaseServer


class ServerRequestHandler(TransactionManager):
    """Handle client connection."""

    def __init__(
        self,
        owner: ModbusBaseServer,
        trace_packet: Callable[[bool, bytes], bytes] | None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None,
        trace_connect: Callable[[bool], None] | None,
    ) -> None:
        """Initialize."""
        host, port = owner.comm_params.source_address or ("", 0)
        params = CommParams(
            comm_name="server",
            comm_type=owner.comm_params.comm_type,
            reconnect_delay=0.0,
            reconnect_delay_max=0.0,
            timeout_connect=0.0,
            host=host,
            port=port,
            handle_local_echo=owner.comm_params.handle_local_echo,
        )
        self.server = owner
        self.running = False
        self.last_request = 0.0
        self.silence_task: asyncio.Task[None] | None = None
        framer = owner.framer(True, self.server.context.getMCB)
        super().__init__(
            params,
            framer,
            0,
            True,
            trace_packet,
            trace_pdu,
            trace_connect,
        )

    def callback_connected(self) -> None:
        """Call when connection is made."""
        super().callback_connected()
        if self.server.comm_params.max_silence:
            self.last_request = monotonic()
            self.silence_task = asyncio.create_task(self.silence_timer())
            self.silence_task.set_name("server silence timer")

    async def silence_timer(self) -> None:
        """Close the connection once it has been silent for max_silence."""
        limit = self.server.comm_params.max_silence
        while (left := limit - (monotonic() - self.last_request)) > 0.0:
            await asyncio.sleep(left)
        Log.info(
            f"Closing silent connection {self.comm_params.comm_name}, "
            f"nothing received for {limit} seconds"
        )
        self.silence_task = None
        self.close()

    def callback_disconnected(self, exc: Exception | None) -> None:
        """Call when connection is lost."""
        super().callback_disconnected(exc)
        if self.silence_task:
            self.silence_task.cancel()
            self.silence_task = None
        if exc is None:
            Log.debug(
                "Handler for stream [{}] has been canceled", self.comm_params.comm_name
            )
        else:
            Log.debug(
                "Client Disconnection {} due to {}",
                self.comm_params.comm_name,
                exc,
            )
        self.running = False

    def callback_data(self, data: bytes, addr: tuple[Any, ...] | None = None) -> int:
        """Handle received data."""
        self.last_request = monotonic()
        used_len = 0
        tot_len = len(data)
        while True:
            if used_len >= tot_len:
                break
            try:
                new_len = super().callback_data(data[used_len:], addr)
            except ModbusIOException as exc:
                function_code = 0x00 if exc.fcode is None else exc.fcode
                response = PDUexception(
                    exc.dev_id,
                    function_code,
                    ExcCodes.ILLEGAL_FUNCTION,
                    transaction_id=exc.transaction_id,
                )
                new_len = exc.used_len
                self.count_io_exception(exc.dev_id)
                if not self.is_silent(exc.dev_id):
                    self.server_send(response, addr)
            used_len += new_len
            if self.last_pdu:
                self.loop.call_soon(
                    partial(self.handle_later, self.last_pdu, self.last_addr)
                )
            if not new_len:
                break
        return used_len

    def handle_later(self, pdu: ModbusPdu, addr: tuple[Any, ...] | None) -> None:
        """Change sync (async not allowed in call_soon) to async."""
        asyncio.run_coroutine_threadsafe(self.handle_request(pdu, addr), self.loop)

    async def handle_request(
        self, pdu: ModbusPdu, addr: tuple[Any, ...] | None = None
    ) -> None:
        """Handle request."""
        try:
            if (dev_list := self.server.context.get_device_ids(pdu.dev_id)) is None:
                raise NoSuchIdException
            if self.server.broadcast_enable and not pdu.dev_id:
                # if broadcasting then execute on all device contexts,
                # note response will be ignored
                for dev_id in dev_list:
                    dev_pdu = copy(pdu)
                    dev_pdu.dev_id = dev_id
                    try:
                        await self.execute_pdu(dev_pdu, dev_id, broadcast=True)
                    except Exception as exc:  # pylint: disable=broad-except
                        # the other devices must still get the request
                        Log.error(
                            "Device {} unable to fulfill broadcast: {}; {}",
                            dev_id,
                            exc,
                            traceback.format_exc(),
                        )
                return
            if (
                response := await self.execute_pdu(pdu, cast(int, dev_list[0]))
            ) is None:
                return

        except NoSuchIdException:
            if self.server.ignore_missing_devices:
                Log.debug("ignoring request for unknown device id: {}", pdu.dev_id)
                return  # the client will simply timeout waiting for a response
            Log.error("requested device id does not exist: {}", pdu.dev_id)
            response = PDUexception(0, pdu.function_code, ExcCodes.GATEWAY_NO_RESPONSE)
        except Exception as exc:  # pylint: disable=broad-except  # pragma: no cover
            Log.error(
                "Datastore unable to fulfill request: {}; {}",
                exc,
                traceback.format_exc(),
            )
            response = PDUexception(0, pdu.function_code, ExcCodes.DEVICE_FAILURE)
        response.transaction_id = pdu.transaction_id
        response.dev_id = pdu.dev_id
        self.server_send(response, addr)

    async def execute_pdu(
        self, pdu: ModbusPdu, dev_id: int, broadcast: bool = False
    ) -> ModbusPdu | None:
        """Execute request on its device, None means the device does not answer."""
        control = self.server.context.getMCB(dev_id)
        pdu.control = control
        was_silent = control.ListenOnly
        control.Counter.BusMessage += 1
        control.Counter.DeviceMessage += 1
        response = await pdu.build_response(
            self.server.context.async_getValues, self.server.context.async_setValues
        )
        if broadcast:
            return None
        # the block decides the answer: a device that was or is silent answers
        # nothing, neither the request that put it there nor the restart that
        # took it out. A write never reaches the store, because the request
        # itself asks the block first (ModbusPdu.store_write_allowed).
        if was_silent or control.ListenOnly:
            control.Counter.DeviceNoResponse += 1
            return None
        if isinstance(response, PDUexception):
            control.Counter.BusExceptionError += 1
            if response.exception_code == ExcCodes.DEVICE_BUSY:
                control.Counter.DEVICE_BUSY += 1
            elif response.exception_code == ExcCodes.NEGATIVE_ACKNOWLEDGE:
                control.Counter.DeviceNAK += 1
            return response
        if not isinstance(
            pdu,
            (
                PDUclearCounters,
                PDUgetCommEventCounter,
                PDUrestartCommunicationsOption,
            ),
        ):
            control.addEvent(RemoteSendEvent())
        return response

    def count_io_exception(self, dev_id: int) -> None:
        """Count a request the framer could not decode."""
        if (xdev_id := self.server.context.get_device_ids(dev_id)) is None:
            return
        control = self.server.context.getMCB(xdev_id[0])
        control.Counter.BusMessage += 1
        control.Counter.DeviceMessage += 1
        if control.ListenOnly:
            control.Counter.DeviceNoResponse += 1
        else:
            control.Counter.BusExceptionError += 1

    def is_silent(self, dev_id: int) -> bool:
        """Check if the device is in listen only mode, or missing and ignored."""
        if (xdev_id := self.server.context.get_device_ids(dev_id)) is None:
            return self.server.ignore_missing_devices
        return self.server.context.getMCB(xdev_id[0]).ListenOnly

    def server_send(self, pdu: ModbusPdu | None, addr: tuple[Any, ...] | None) -> None:
        """Send message, a broadcast is never answered."""
        if not pdu or (self.server.broadcast_enable and not pdu.dev_id):
            Log.debug("Skipping sending response!!")
        else:
            self.pdu_send(pdu, addr=addr)
