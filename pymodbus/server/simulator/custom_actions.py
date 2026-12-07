"""Datastore simulator, custom actions."""

from typing import Any


def device_reset(_registers: list[Any], _inx: int, _cell: Any) -> None:
    """Use example custom action."""


custom_actions_dict = {
    "umg804_reset": device_reset,
}
