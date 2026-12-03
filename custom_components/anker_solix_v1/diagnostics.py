"""Diagnostics download."""

from __future__ import annotations

from dataclasses import asdict

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

TO_REDACT = {"serial", "host"}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry) -> dict:
    c = entry.runtime_data
    return {
        "entry": async_redact_data({**entry.data, **entry.options}, TO_REDACT),
        "identity": async_redact_data(asdict(c.identity), TO_REDACT),
        "register_fc": c.client.register_fc,
        "read_only": c.read_only,
        "data": c.raw_last,
    }
