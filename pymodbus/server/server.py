"""Implementation of a Threaded Modbus Server."""

from __future__ import annotations

import ssl
from collections.abc import Callable

from ..datastore import ModbusServerContext
from ..framer import FramerType
from ..pdu import ModbusDeviceIdentification, ModbusPdu
from ..simulator import SimDevice
from ..transport import CommParams, CommType
from .base import MAX_CONNECTIONS, ModbusBaseServer


class ModbusTcpServer(ModbusBaseServer):
    """A modbus threaded tcp socket server.

    .. tip::
        Remember to call serve_forever to start server.
    """

    def __init__(
        self,
        context: ModbusServerContext | SimDevice | list[SimDevice],
        *,
        framer: FramerType = FramerType.SOCKET,
        identity: ModbusDeviceIdentification | None = None,
        address: tuple[str, int] = ("", 502),
        ignore_missing_devices: bool = False,
        broadcast_enable: bool = False,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
        custom_pdu: list[type[ModbusPdu]] | None = None,
        max_connections: int = MAX_CONNECTIONS,
        max_silence: float = 0.0,
    ):
        """Initialize the socket server.

        If the identify structure is not passed in, the ModbusControlBlock
        uses its own empty structure.

        :param context: The ModbusServerContext datastore
        :param framer: The framer strategy to use
        :param identity: An optional identify structure
        :param address: An optional (interface, port) to bind to.
        :param ignore_missing_devices: True to not send errors on a missing device
        :param broadcast_enable: True to treat dev_id 0 as broadcast address,
                        False to treat 0 as any other dev_id
        :param trace_packet: Called with bytestream received/to be sent
        :param trace_pdu: Called with PDU received/to be sent
        :param trace_connect: Called when connected/disconnected
        :param custom_pdu: list of ModbusPdu custom classes
        :param max_connections: Maximum number of connections (1-100)
        :param max_silence: Seconds a connection may stay silent before it is
                        closed (0 - 3600), 0 (default) to never close an idle connection
        """
        params = getattr(
            self,
            "tls_setup",
            CommParams(
                comm_type=CommType.TCP,
                comm_name="server_listener",
                reconnect_delay=0.0,
                reconnect_delay_max=0.0,
                timeout_connect=0.0,
            ),
        )
        params.source_address = address
        params.max_connections = max_connections
        params.max_silence = max_silence
        super().__init__(
            params,
            context,
            ignore_missing_devices,
            broadcast_enable,
            identity,
            framer,
            trace_packet,
            trace_pdu,
            trace_connect,
            custom_pdu,
        )


class ModbusTlsServer(ModbusTcpServer):
    """A modbus threaded tls socket server.

    .. tip::
        Remember to call serve_forever to start server.
    """

    def __init__(
        self,
        context: ModbusServerContext | SimDevice | list[SimDevice],
        *,
        framer: FramerType = FramerType.SOCKET,
        identity: ModbusDeviceIdentification | None = None,
        address: tuple[str, int] = ("", 502),
        sslctx: ssl.SSLContext | None = None,
        ignore_missing_devices: bool = False,
        broadcast_enable: bool = False,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
        custom_pdu: list[type[ModbusPdu]] | None = None,
        max_connections: int = MAX_CONNECTIONS,
        max_silence: float = 0.0,
    ):
        """Overloaded initializer for the socket server.

        If the identify structure is not passed in, the ModbusControlBlock
        uses its own empty structure.

        :param context: The ModbusServerContext datastore
        :param framer: The framer strategy to use
        :param identity: An optional identify structure
        :param address: An optional (interface, port) to bind to.
        :param sslctx: The SSLContext to use for TLS
        :param ignore_missing_devices: True to not send errors on a  missing device
        :param broadcast_enable: True to treat dev_id 0 as broadcast address,
                        False to treat 0 as any other dev_id
        :param trace_packet: Called with bytestream received/to be sent
        :param trace_pdu: Called with PDU received/to be sent
        :param trace_connect: Called when connected/disconnected
        :param custom_pdu: list of ModbusPdu custom classes
        :param max_connections: Maximum number of connections (1 - 100)
        :param max_silence: Seconds a connection may stay silent before it is
                        closed (0 - 3600), 0 (default) to never close an idle connection
        """
        if not sslctx:
            raise TypeError(
                "Cannot start server without a certificate, please add sslctx="
            )
        self.tls_setup = CommParams(
            comm_type=CommType.TLS,
            comm_name="server_listener",
            reconnect_delay=0.0,
            reconnect_delay_max=0.0,
            timeout_connect=0.0,
            sslctx=sslctx,
        )
        super().__init__(
            context,
            framer=framer,
            identity=identity,
            address=address,
            ignore_missing_devices=ignore_missing_devices,
            broadcast_enable=broadcast_enable,
            trace_packet=trace_packet,
            trace_pdu=trace_pdu,
            trace_connect=trace_connect,
            custom_pdu=custom_pdu,
            max_connections=max_connections,
            max_silence=max_silence,
        )


class ModbusUdpServer(ModbusBaseServer):
    """A modbus threaded udp socket server.

    .. tip::
        Remember to call serve_forever to start server.
    """

    def __init__(
        self,
        context: ModbusServerContext | SimDevice | list[SimDevice],
        *,
        framer: FramerType = FramerType.SOCKET,
        identity: ModbusDeviceIdentification | None = None,
        address: tuple[str, int] = ("", 502),
        ignore_missing_devices: bool = False,
        broadcast_enable: bool = False,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
        custom_pdu: list[type[ModbusPdu]] | None = None,
        max_connections: int = MAX_CONNECTIONS,
        max_silence: float = 0.0,
    ):
        """Overloaded initializer for the socket server.

        If the identify structure is not passed in, the ModbusControlBlock
        uses its own empty structure.

        :param context: The ModbusServerContext datastore
        :param framer: The framer strategy to use
        :param identity: An optional identify structure
        :param address: An optional (interface, port) to bind to.
        :param ignore_missing_devices: True to not send errors on a  missing device
        :param broadcast_enable: True to treat dev_id 0 as broadcast address,
                            False to treat 0 as any other dev_id
        :param trace_packet: Called with bytestream received/to be sent
        :param trace_pdu: Called with PDU received/to be sent
        :param trace_connect: Called when connected/disconnected
        :param custom_pdu: list of ModbusPdu custom classes
        :param max_connections: Maximum number of connections (1 - 100)
        :param max_silence: Seconds a connection may stay silent before it is
                        closed (0 - 3600), 0 (default) to never close an idle connection
        """
        # ----------------
        params = CommParams(
            comm_type=CommType.UDP,
            comm_name="server_listener",
            source_address=address,
            reconnect_delay=0.0,
            reconnect_delay_max=0.0,
            timeout_connect=0.0,
            max_connections=max_connections,
            max_silence=max_silence,
        )
        super().__init__(
            params,
            context,
            ignore_missing_devices,
            broadcast_enable,
            identity,
            framer,
            trace_packet,
            trace_pdu,
            trace_connect,
            custom_pdu,
        )


class ModbusSerialServer(ModbusBaseServer):
    """A modbus threaded serial socket server.

    .. tip::
        Remember to call serve_forever to start server.
    """

    def __init__(
        self,
        context: ModbusServerContext | SimDevice | list[SimDevice],
        *,
        framer: FramerType = FramerType.RTU,
        identity: ModbusDeviceIdentification | None = None,
        port: str = "",
        stopbits: int = 1,
        bytesize: int = 8,
        parity: str = "N",
        baudrate: int = 19200,
        timeout: float = 3,
        handle_local_echo: bool = False,
        ignore_missing_devices: bool = False,
        broadcast_enable: bool = False,
        reconnect_delay: float = 2,
        trace_packet: Callable[[bool, bytes], bytes] | None = None,
        trace_pdu: Callable[[bool, ModbusPdu], ModbusPdu] | None = None,
        trace_connect: Callable[[bool], None] | None = None,
        custom_pdu: list[type[ModbusPdu]] | None = None,
    ):
        """Initialize the socket server.

        If the identity structure is not passed in, the ModbusControlBlock
        uses its own empty structure.
        :param context: The ModbusServerContext datastore
        :param framer: The framer strategy to use, default FramerType.RTU
        :param identity: An optional identify structure
        :param port: The serial port to attach to
        :param stopbits: Number of stop bits 1 or 2. (Note: 1.5 might work on non-POSIX systems)
        :param bytesize: The bytesize of the serial messages
        :param parity: Which kind of parity to use
        :param baudrate: The baud rate to use for the serial device
        :param timeout: The timeout to use for the serial device
        :param handle_local_echo: (optional) Discard local echo from dongle.
        :param ignore_missing_devices: True to not send errors on a  missing device
        :param broadcast_enable: True to treat dev_id 0 as broadcast address,
                            False to treat 0 as any other dev_id
        :param reconnect_delay: reconnect delay in seconds
        :param trace_packet: Called with bytestream received/to be sent
        :param trace_pdu: Called with PDU received/to be sent
        :param trace_connect: Called when connected/disconnected
        :param custom_pdu: list of ModbusPdu custom classes
        """
        params = CommParams(
            comm_type=CommType.SERIAL,
            comm_name="server_listener",
            reconnect_delay=reconnect_delay,
            reconnect_delay_max=0.0,
            timeout_connect=timeout,
            source_address=(port, 0),
            bytesize=bytesize,
            parity=parity,
            baudrate=baudrate,
            stopbits=stopbits,
            handle_local_echo=handle_local_echo,
        )
        super().__init__(
            params,
            context,
            ignore_missing_devices,
            broadcast_enable,
            identity,
            framer,
            trace_packet,
            trace_pdu,
            trace_connect,
            custom_pdu,
        )
