"""Simulator data model implementation.

**REMARK** This class is internal to the server/simulator.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence

from ..constants import ExcCodes
from ..pdu import ModbusControlBlock
from .simdevice import SimDevice
from .simruntime import SimRuntime


class SimCore:
    """Handler for the simulator/server."""

    def __init__(self, devices: SimDevice | list[SimDevice]) -> None:
        """Build datastore."""
        if not isinstance(devices, list):
            if not isinstance(devices, SimDevice):
                raise TypeError(
                    "devices= is not a SimDevice or list of SimDevice entry"
                )
            devices = [devices]
        if not devices:
            raise TypeError("devices= must contain at least one SimDevice entry")
        self.devices: dict[int, SimRuntime] = {}
        for inx, device in enumerate(devices):
            if not isinstance(device, SimDevice):
                raise TypeError(f"devices=list[{inx}] is not a SimDevice entry")
            if device.id in self.devices:
                raise TypeError(
                    f"devices= device_id: {device.id} in multiple SimDevice entries"
                )
            self.devices[device.id] = SimRuntime(device)
        self.dev_ids = sorted(self.devices.keys())

    def get_device_ids(self, dev_id: int) -> list[int] | None:
        """Return list of device ids."""
        if dev_id in self.dev_ids:
            return [dev_id]
        if not dev_id:
            return self.dev_ids
        if not self.dev_ids[0]:
            return [self.dev_ids[0]]
        return None

    def getMCB(self, device_id: int) -> ModbusControlBlock:
        """Get ModbusControlBlock assigned to device."""
        return self.devices[device_id].mcb

    async def async_getValues(
        self, device_id: int, func_code: int, address: int, count: int = 1
    ) -> list[int] | list[bool] | ExcCodes:
        """Get `count` values from datastore."""
        dev_ids = self.get_device_ids(device_id)
        if not dev_ids or not len(dev_ids) == 1:
            raise TypeError(
                f"device_id {device_id} not defined or broadcast without dev_id 0 defined."
            )
        return await self.devices[dev_ids[0]].async_getValues(func_code, address, count)

    async def async_setValues(
        self,
        device_id: int,
        func_code: int,
        address: int,
        values: Sequence[int] | Sequence[bool],
    ) -> ExcCodes | None:
        """Set the datastore with the supplied values."""
        try:
            struct.pack(f">{len(values)}H", *values)
        except struct.error as exc:
            raise TypeError(f"values {values} are not all integers 0..65535") from exc
        dev_ids = self.get_device_ids(device_id)
        if not dev_ids or not len(dev_ids) == 1:
            raise TypeError(
                f"device_id {device_id} not defined or broadcast without dev_id 0 defined."
            )
        return await self.devices[dev_ids[0]].async_setValues(
            func_code, address, values
        )
