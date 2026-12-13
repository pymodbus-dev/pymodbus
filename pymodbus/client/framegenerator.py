"""Modbus client async serial communication."""

from __future__ import annotations

from typing import Self

from ..framer import FRAMER_NAME_TO_CLASS
from ..framer.base import FramerBase, FramerType
from ..pdu import DecodePDU, DefinePDU, ModbusPdu
from .mixin import ModbusClientMixin


class ModbusFrameGenerator(ModbusClientMixin[tuple[bytes, bytes]]):
    """Build requests / simulated responses as bytes representing what goes on the wire.

    Use ModbusFramegenerator just as any other client, make calls as normal.

    The call returns a tuple with the request and a simulatred response as bytes.

    ModbusFrameGenerator also contains a parser for requests and one for responses, allowing
    users to decode bytes captured on the wire, and get it converted to a PDU (modbus data structure).
    """

    def __init__(
        self, framer: FramerType = FramerType.RTU, dev_id: int = 0, start_tid: int = 1
    ) -> None:
        """Initialize an offline RTU or ASCII generator.

        :param framer: Type of frameer to use (encapsulation of modbus message)
        :param dev_id: overwrites dev_id in the individual calls
        :param start_tid: First transaxction id to use for SOCKET frame
        """
        super().__init__()
        try:
            self.framer_client: FramerBase = (FRAMER_NAME_TO_CLASS[framer])(
                DecodePDU(False)
            )
            self.framer_server: FramerBase = (FRAMER_NAME_TO_CLASS[framer])(
                DecodePDU(True)
            )
        except KeyError as exc:
            raise TypeError("Unknown framer") from exc
        if not 0 <= dev_id <= 255:
            raise TypeError("illegal dev_id")
        self.dev_id = dev_id
        self.tid = start_tid

    def register(self, custom_class: type[ModbusPdu]) -> None:
        """Register a custom PDU with the frame decoder."""
        DefinePDU.add_pdu(custom_class)

    def execute(
        self, no_response_expected: bool, request: ModbusPdu
    ) -> tuple[bytes, bytes]:
        """Return the encoded request/response for offline use."""
        _ = no_response_expected
        bytes_req = self.framer_client.buildFrame(request)
        if hasattr(request, "registers"):
            request.registers = [x + 1 for x in range(request.count)]
        if hasattr(request, "bits"):
            request.bits = [True] * request.count
        request.is_request = False
        bytes_resp = self.framer_server.buildFrame(request)
        return bytes_req, bytes_resp

    @property
    def connected(self) -> bool:
        """An offline generator has no active connection."""
        return False

    def is_socket_open(self) -> bool:
        """Return false because the generator never opens a serial port."""
        return False

    def close(self) -> None:
        """Finish offline use without accessing a transport."""

    def __enter__(self) -> Self:
        """Implement the client with enter block."""
        return self

    def __exit__(self, *exc_info: object) -> None:
        """Finish the offline session."""
        self.close()

    def parse_response(self, response: bytes) -> ModbusPdu:
        """Decode the first response to a client, accepting any device address."""
        _, pdu = self.framer_client.handleFrame(response, 0, 0)
        if pdu is None:
            raise ValueError("Failed to decode response")
        return pdu

    def parse_request(self, request: bytes) -> ModbusPdu:
        """Decode the first request from a client, accepting any device address."""
        _, pdu = self.framer_server.handleFrame(request, 0, 0)
        if pdu is None:
            raise ValueError("Failed to decode request")
        return pdu
