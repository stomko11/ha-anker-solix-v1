"""Shared write helper for control entities."""

from __future__ import annotations

from homeassistant.exceptions import HomeAssistantError

from .client import V1Error
from .coordinator import V1Coordinator


async def write(coordinator: V1Coordinator, address: int, value: int) -> None:
    try:
        await coordinator.async_write(address, value)
    except V1Error as err:
        raise HomeAssistantError(f"Anker SOLIX V1: {err}") from err
