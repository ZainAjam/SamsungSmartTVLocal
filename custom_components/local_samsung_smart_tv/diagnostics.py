"""Diagnostics download, for adding support for more models."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_MAC, CONF_TOKEN
from homeassistant.core import HomeAssistant

from .const import CONF_FINGERPRINT
from .coordinator import SamsungIPConfigEntry

TO_REDACT = {CONF_HOST, CONF_MAC, CONF_TOKEN, CONF_FINGERPRINT}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SamsungIPConfigEntry
) -> dict[str, Any]:
    """Return setup data and what the TV last reported."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "state": asdict(coordinator.data),
        "apps_found": watcher.installed
        if (watcher := getattr(coordinator.tv, "watcher", None))
        else None,
        "raw": getattr(coordinator.tv, "raw", {}),
    }
