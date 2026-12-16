"""Samsung TV control over the local "IP Remote" service."""

from __future__ import annotations

from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_MODEL,
    CONF_PORT,
    CONF_TOKEN,
    Platform,
)
from homeassistant.core import HomeAssistant

from .api import DEFAULT_PORT, SamsungIPClient
from .backends import IPRemoteBackend, WebSocketBackend
from .const import (
    CONF_APPS,
    CONF_FINGERPRINT,
    CONF_METHOD,
    CONF_RENDERER,
    METHOD_WEBSOCKET,
)
from .coordinator import SamsungIPConfigEntry, SamsungIPCoordinator
from .models import find_profile
from .ws_api import SamsungWSClient

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
]


async def async_setup_entry(hass: HomeAssistant, entry: SamsungIPConfigEntry) -> bool:
    """Set up one TV."""
    data = entry.data
    profile = find_profile(data.get(CONF_MODEL))
    if data.get(CONF_METHOD) == METHOD_WEBSOCKET:
        tv = WebSocketBackend(
            SamsungWSClient(
                data[CONF_HOST],
                token=data[CONF_TOKEN],
                fingerprint=data[CONF_FINGERPRINT],
                mac=data.get(CONF_MAC),
            ),
            direct_input=profile.direct_input if profile else True,
            renderer=data.get(CONF_RENDERER, True),
            apps=data.get(CONF_APPS),
        )
    else:
        tv = IPRemoteBackend(
            SamsungIPClient(
                data[CONF_HOST],
                port=data.get(CONF_PORT, DEFAULT_PORT),
                token=data[CONF_TOKEN],
                fingerprint=data[CONF_FINGERPRINT],
            ),
            app_launch=profile.app_launch if profile else True,
        )
    coordinator = SamsungIPCoordinator(hass, entry, tv)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SamsungIPConfigEntry) -> bool:
    """Unload one TV."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
