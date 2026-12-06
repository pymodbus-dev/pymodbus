"""Framer."""

__all__ = [
    "FramerAscii",
    "FramerBase",
    "FramerRTU",
    "FramerSocket",
    "FramerType",
]

from .ascii import FramerAscii
from .base import FramerBase, FramerType
from .rtu import FramerRTU
from .socket import FramerSocket


FRAMER_NAME_TO_CLASS = {
    FramerType.ASCII: FramerAscii,
    FramerType.RTU: FramerRTU,
    FramerType.SOCKET: FramerSocket,
}
