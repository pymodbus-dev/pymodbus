"""Implementation of a Threaded Modbus Server."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from ..datastore import ModbusServerContext
from ..exceptions import ParameterException
from ..framer import FRAMER_NAME_TO_CLASS
from ..framer.base import FramerType
from ..logging import Log
from ..pdu import (
    ModbusControlBlock,
    ModbusDeviceIdentification,
    ModbusPdu,
)
from ..simulator import SimDevice
from ..simulator.simcore import SimCore
from ..transport import CommParams, ModbusProtocol
from .requesthandler import ServerRequestHandler


MAX_CONNECTIONS = 100
MAX_SILENCE = 3600.0


class ModbusBaseServer(ModbusProtocol):
    """Common functionality for all server classes."""

    active_server: ModbusBaseServer | None = None

    def __init__(
        self,
        params: CommParams,
        context: ModbusServerContext | SimDevice | list[SimDevice],
        ignore_missing_devices: bool,
        broadcast_enable: bool,
        framer: FramerType,
        trace_packet: Callable[[bool, bytes], bytes] | None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None,
        trace_connect: Callable[[bool], None] | None,
    ) -> None:
        """Initialize base server."""
        if not 0 < params.max_connections <= MAX_CONNECTIONS:
            raise ParameterException(
                f"max_connections= must be between 0 and {MAX_CONNECTIONS}."
            )
        if not 0.0 <= params.max_silence <= MAX_SILENCE:
            raise ParameterException(
                f"max_silence= must be between 0 and {MAX_SILENCE}."
            )
        super().__init__(
            params,
            True,
        )
        self.loop = asyncio.get_running_loop()
        self.context: ModbusServerContext | SimCore
        if not isinstance(context, ModbusServerContext):
            self.context = SimCore(context)
        elif context.simdevices:
            self.context = SimCore(context.simdevices)
        elif context.old_simulator:
            self.context = context
        else:
            raise ParameterException("context= contains unknown object.")
        identity = ModbusDeviceIdentification(
            info_name={
                "VendorName": "Pymodbus",
                "ProductCode": "PM",
                "VendorUrl": "https://github.com/pymodbus-dev/pymodbus/",
                "ProductName": "Pymodbus Server",
                "ModelName": "Pymodbus Server",
                "MajorMinorRevision": "X.XX",
            }
        )
        self.control = ModbusControlBlock(identity=identity)
        self.ignore_missing_devices = ignore_missing_devices
        self.broadcast_enable = broadcast_enable
        self.trace_packet = trace_packet
        self.trace_pdu = trace_pdu
        self.trace_connect = trace_connect
        try:
            self.framer = FRAMER_NAME_TO_CLASS[framer]
        except KeyError as exc:
            raise TypeError("Unknown framer") from exc
        self.serving: asyncio.Future[bool] = asyncio.Future()
        ModbusBaseServer.active_server = self

    def callback_new_connection(self) -> ServerRequestHandler:
        """Handle incoming connect."""
        return ServerRequestHandler(
            self, self.trace_packet, self.trace_pdu, self.trace_connect
        )

    async def shutdown(self) -> None:
        """Close server."""
        if not self.serving.done():
            self.serving.set_result(True)
        self.close()

    async def serve_forever(self, *, background: bool = False) -> None:
        """Start endless loop."""
        if self.transport:
            raise RuntimeError(
                "Can't call serve_forever on an already running server object"
            )
        if not await self.listen():
            raise RuntimeError("Could not start listen, please check address.")
        Log.info("Server listening.")
        if not background:
            with suppress(asyncio.exceptions.CancelledError):
                await self.serving
            Log.info("Server graceful shutdown.")

    def callback_connected(self) -> None:
        """Call when connection is successful."""
        raise RuntimeError("callback_connected should never be called")

    def callback_disconnected(self, exc: Exception | None) -> None:
        """Call when connection is lost."""
        raise RuntimeError("callback_disconnected should never be called")

    def callback_data(self, data: bytes, addr: tuple[Any, ...] | None = None) -> int:
        """Handle received data."""
        raise RuntimeError("callback_data should never be called")

    async def async_getValues(
        self, device_id: int, func_code: int, address: int, count: int = 1
    ) -> list[int] | list[bool]:
        """Get `count` values from datastore.

        :param device_id: the device being addressed
        :param func_code: The function we are working with
        :param address: The starting address
        :param count: The number of values to retrieve
        :returns: The requested values from a:a+c
        """
        res = await self.context.async_getValues(device_id, func_code, address, count)
        if not isinstance(res, list):
            raise TypeError("Illegal external call to server.async_getValues")
        return res

    async def async_setValues(
        self,
        device_id: int,
        func_code: int,
        address: int,
        values: list[int] | list[bool],
    ) -> None:
        """Set the datastore with the supplied values.

        :param device_id: the device being addressed
        :param func_code: The function we are working with
        :param address: The starting address
        :param values: The new values to be set
        """
        if await self.context.async_setValues(device_id, func_code, address, values):
            raise TypeError("Illegal external call to server.async_setValues")
