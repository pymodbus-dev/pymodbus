"""Modbus client async serial communication."""

from __future__ import annotations

import contextlib
import sys
import time
from collections.abc import Callable
from copy import copy
from functools import partial
from typing import Any

from ..exceptions import ConnectionException
from ..framer import FRAMER_NAME_TO_CLASS, FramerType
from ..logging import Log
from ..pdu import DecodePDU, ModbusPdu
from ..transport import CommParams, CommType
from .base import ModbusBaseClient, ModbusBaseSyncClient
from .mixin import ModbusClientMixin


with contextlib.suppress(ImportError):
    import serial


class AsyncModbusSerialClient(ModbusBaseClient):
    """**AsyncModbusSerialClient**.

    Fixed parameters:

    :param port: Serial port used for communication.

    Optional parameters:

    :param framer: Framer name, default FramerType.RTU
    :param baudrate: Bits per second.
    :param bytesize: Number of bits per byte 7-8.
    :param parity: 'E'ven, 'O'dd or 'N'one
    :param stopbits: Number of stop bits 1 or 2. (Note: 1.5 might work on non-POSIX systems)
    :param handle_local_echo: Discard local echo from dongle.
    :param name: Set communication name, used in logging
    :param reconnect_delay: Minimum delay when reconnecting, in seconds (use decimals for milliseconds).
    :param reconnect_delay_max: Maximum delay when reconnecting, in seconds (use decimals for milliseconds).
    :param timeout: Timeout for connecting and receiving data, in seconds (use decimals for milliseconds).
    :param retries: Max number of retries per request.
    :param trace_packet: Called with bytestream received/to be sent
    :param trace_pdu: Called with PDU received/to be sent
    :param trace_connect: Called when connected/disconnected

    .. tip::
        The trace methods allow to modify the datastream/pdu !

    .. tip::
        **reconnect_delay** doubles automatically with each unsuccessful connect, from
        **reconnect_delay** to **reconnect_delay_max**.
        Set `reconnect_delay=0` to avoid automatic reconnection.

    Example::

        from pymodbus.client import AsyncModbusSerialClient

        async def run():
            client = AsyncModbusSerialClient("dev/serial0")

            await client.connect()
            ...
            client.close()

    Please refer to :ref:`Pymodbus internals` for advanced usage.
    """

    def __init__(
        self,
        port: str,
        *,
        framer: FramerType = FramerType.RTU,
        baudrate: int = 19200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: int = 1,
        handle_local_echo: bool = False,
        name: str = "comm",
        reconnect_delay: float = 0.1,
        reconnect_delay_max: float = 300,
        timeout: float = 3,
        retries: int = 3,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
    ) -> None:
        """Initialize Asyncio Modbus Serial Client."""
        if "serial" not in sys.modules:  # pragma: no cover
            raise RuntimeError(
                "Serial client requires pyserial "
                'Please install with "pip install pyserial" and try again.'
            )
        if framer not in [FramerType.ASCII, FramerType.RTU]:
            raise TypeError("Only FramerType RTU/ASCII allowed.")
        self.comm_params = CommParams(
            comm_type=CommType.SERIAL,
            host=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            handle_local_echo=handle_local_echo,
            comm_name=name,
            reconnect_delay=reconnect_delay,
            reconnect_delay_max=reconnect_delay_max,
            timeout_connect=timeout,
        )
        ModbusBaseClient.__init__(
            self,
            framer,
            retries,
            self.comm_params,
            trace_packet,
            trace_pdu,
            trace_connect,
        )


class ModbusSerialClient(ModbusBaseSyncClient):
    """**ModbusSerialClient**.

    Fixed parameters:

    :param port: Serial port used for communication.

    Optional parameters:

    :param framer: Framer name, default FramerType.RTU
    :param baudrate: Bits per second.
    :param bytesize: Number of bits per byte 7-8.
    :param parity: 'E'ven, 'O'dd or 'N'one
    :param stopbits: Number of stop bits 1 or 2. (Note: 1.5 might work on non-POSIX systems)
    :param handle_local_echo: Discard local echo from dongle.
    :param name: Set communication name, used in logging
    :param reconnect_delay: Not used in the sync client
    :param reconnect_delay_max: Not used in the sync client
    :param timeout: Timeout for connecting and receiving data, in seconds.
    :param retries: Max number of retries per request.
    :param trace_packet: Called with bytestream received/to be sent
    :param trace_pdu: Called with PDU received/to be sent
    :param trace_connect: Called when connected/disconnected

    .. tip::
        The trace methods allow to modify the datastream/pdu !

    Example::

        from pymodbus.client import ModbusSerialClient

        def run():
            client = ModbusSerialClient("dev/serial0")

            client.connect()
            ...
            client.close()

    Please refer to :ref:`Pymodbus internals` for advanced usage.
    """

    def __init__(
        self,
        port: str,
        *,
        framer: FramerType = FramerType.RTU,
        baudrate: int = 19200,
        bytesize: int = 8,
        parity: str = "N",
        stopbits: int = 1,
        handle_local_echo: bool = False,
        name: str = "comm",
        reconnect_delay: float = 0.1,
        reconnect_delay_max: float = 300,
        timeout: float = 3,
        retries: int = 3,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
    ) -> None:
        """Initialize Modbus Serial Client."""
        if "serial" not in sys.modules:  # pragma: no cover
            raise RuntimeError(
                "Serial client requires pyserial "
                'Please install with "pip install pyserial" and try again.'
            )
        if framer not in [FramerType.ASCII, FramerType.RTU]:
            raise TypeError("Only RTU/ASCII allowed.")
        self.comm_params = CommParams(
            comm_type=CommType.SERIAL,
            host=port,
            baudrate=baudrate,
            bytesize=bytesize,
            parity=parity,
            stopbits=stopbits,
            handle_local_echo=handle_local_echo,
            comm_name=name,
            reconnect_delay=reconnect_delay,
            reconnect_delay_max=reconnect_delay_max,
            timeout_connect=timeout,
        )
        super().__init__(
            framer,
            retries,
            self.comm_params,
            trace_packet,
            trace_pdu,
            trace_connect,
        )
        self.socket: serial.Serial | None = None
        self._t0 = float(1 + bytesize + stopbits) / baudrate

        # Check every 4 bytes / 2 registers if the reading is ready
        self._recv_interval = self._t0 * 4
        # Set a minimum of 1ms for high baudrates
        self._recv_interval = max(self._recv_interval, 0.001)

        self.inter_byte_timeout: float = 0
        if baudrate <= 19200:
            self.inter_byte_timeout = 1.5 * self._t0

    @property
    def connected(self) -> bool:
        """Check if socket exists."""
        return self.socket is not None

    def connect(self) -> bool:
        """Connect to the modbus serial server."""
        if self.socket:
            return True
        try:
            self.socket = serial.serial_for_url(
                self.comm_params.host,
                timeout=self.comm_params.timeout_connect,
                write_timeout=self.comm_params.timeout_connect,
                bytesize=self.comm_params.bytesize,
                stopbits=self.comm_params.stopbits,
                baudrate=self.comm_params.baudrate,
                parity=self.comm_params.parity,
                exclusive=True,
            )
            self.socket.inter_byte_timeout = self.inter_byte_timeout
        # except serial.SerialException as msg:
        # pyserial raises undocumented exceptions like termios
        except Exception as msg:  # pylint: disable=broad-exception-caught
            Log.error("{}", msg)
            self.close()
        return self.socket is not None

    def close(self) -> None:
        """Close the underlying socket connection."""
        if self.socket:
            self.socket.close()
        self.socket = None

    def _in_waiting(self) -> int:
        """Return waiting bytes."""
        waiting: int = (
            getattr(self.socket, "in_waiting")
            if hasattr(self.socket, "in_waiting")
            else getattr(self.socket, "inWaiting")()
        )
        return waiting

    def send(self, request: bytes, addr: tuple[Any, ...] | None = None) -> int:
        """Send data on the underlying socket."""
        _ = addr
        if not self.socket:
            raise ConnectionException(str(self))
        if request:
            try:
                if waitingbytes := self._in_waiting():
                    result = self.socket.read(waitingbytes)
                    Log.warning("Cleanup recv buffer before send: {}", result, ":hex")
                if (size := self.socket.write(request)) is None:  # pragma: no cover
                    size = 0
                return size
            except (BlockingIOError, InterruptedError):
                raise
            except serial.SerialTimeoutException:
                raise ConnectionException(str(self)) from None
            except OSError:
                self.close()
                raise ConnectionException(str(self)) from None
        return 0

    def _wait_for_data(self) -> int:
        """Wait for data."""
        size = 0
        more_data = False
        condition = partial(
            lambda start, timeout: (time.time() - start) <= timeout,
            timeout=self.comm_params.timeout_connect,
        )
        start = time.time()
        while condition(start):
            available = self._in_waiting()
            if (more_data and not available) or (more_data and available == size):
                break
            if available and available != size:
                more_data = True
                size = available
            time.sleep(self._recv_interval)
        else:
            # Data may have arrived while sleeping past the timeout.
            size = self._in_waiting()
        return size

    def recv(self, size: int | None) -> bytes:
        """Read data from the underlying descriptor."""
        if not self.socket:
            raise ConnectionException(str(self))
        try:
            if size is None:
                size = self._wait_for_data()
            if size > self._in_waiting():
                self._wait_for_data()
            return self.socket.read(size)
        except (BlockingIOError, InterruptedError):
            raise
        except OSError:
            self.close()
            raise ConnectionException(str(self)) from None

    def is_socket_open(self) -> bool:
        """Check if socket is open."""
        if self.socket:
            return self.socket.is_open
        return False

    def __repr__(self) -> str:
        """Return string representation."""
        return (
            f"<{self.__class__.__name__} at {hex(id(self))} socket={self.socket}, "
            f"framer={self.framer}, timeout={self.comm_params.timeout_connect}>"
        )


class ModbusFrameGenerator(
    ModbusClientMixin[bytes], contextlib.AbstractContextManager["ModbusFrameGenerator"]
):
    """Build serial requests and decode responses offline.

    ``slave`` selects the device address used when generating requests. Responses
    can come from any device, as required by passive capture consumers.
    """

    def __init__(self, framer: FramerType = FramerType.RTU, slave: int = 0) -> None:
        """Initialize an offline RTU or ASCII generator."""
        super().__init__()
        if framer not in (FramerType.RTU, FramerType.ASCII):
            raise TypeError("Only RTU/ASCII allowed.")
        self.framer = FRAMER_NAME_TO_CLASS[framer](DecodePDU(False))
        self.slave = slave

    def register(self, custom_response_class: type[ModbusPdu]) -> None:
        """Register a custom response with the frame decoder."""
        DecodePDU.add_pdu(custom_response_class)

    def build_request(self, request: ModbusPdu) -> bytes:
        """Frame the request using the configured device address."""
        message = copy(request)
        message.dev_id = self.slave
        return self.framer.buildFrame(message)

    def execute(self, no_response_expected: bool, request: ModbusPdu) -> bytes:
        """Return the encoded request for offline use."""
        return self.build_request(request)

    def send(self, request: bytes, addr: tuple[Any, ...] | None = None) -> int:
        """Report the request length without transmitting."""
        _ = addr
        return len(request) if request else 0

    def recv(self, size: int | None) -> bytes:
        """Return an empty stream for this offline generator."""
        _ = size
        return b""

    def connect(self) -> bool:
        """Keep the generator offline, including inside a context manager."""
        return False

    @property
    def connected(self) -> bool:
        """An offline generator has no active connection."""
        return False

    def is_socket_open(self) -> bool:
        """Return false because the generator never opens a serial port."""
        return False

    def close(self) -> None:
        """Finish offline use without accessing a transport."""

    def __exit__(self, *exc_info: object) -> None:
        """Finish the offline session."""
        self.close()

    def parse_response(self, response: bytes) -> ModbusPdu:
        """Decode the first available response, accepting any device address."""
        _, pdu = self.framer.handleFrame(response, 0, 0)
        if pdu is None:
            raise ValueError("Failed to decode response")
        return pdu
