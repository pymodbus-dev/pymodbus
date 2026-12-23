"""Framer."""

from .base import FramerAscii, FramerRTU, FramerSocket, FramerType


FRAMER_NAME_TO_CLASS = {
    FramerType.ASCII: FramerAscii,
    FramerType.RTU: FramerRTU,
    FramerType.SOCKET: FramerSocket,
}
