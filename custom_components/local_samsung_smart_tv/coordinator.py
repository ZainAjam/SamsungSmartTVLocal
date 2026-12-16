"""Polling for Local Samsung Smart TV."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SamsungIPAuthError, SamsungIPError
from .backends import IPRemoteBackend, TVState, WebSocketBackend
from .const import DOMAIN, SCAN_INTERVAL_SECONDS

_LOGGER = logging.getLogger(__name__)

type SamsungIPConfigEntry = ConfigEntry[SamsungIPCoordinator]


class SamsungIPCoordinator(DataUpdateCoordinator[TVState]):
    """Poll one TV."""

    config_entry: SamsungIPConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SamsungIPConfigEntry,
        tv: IPRemoteBackend | WebSocketBackend,
    ) -> None:
        """Initialize."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECONDS),
            # The default 10 s cooldown makes the UI lag behind commands, and
            # an immediate read can return the value from before the command.
            request_refresh_debouncer=Debouncer(
                hass, _LOGGER, cooldown=1.0, immediate=False
            ),
        )
        self.tv = tv

    async def _async_update_data(self) -> TVState:
        try:
            return await self.tv.get_state()
        except SamsungIPAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except SamsungIPError as err:
            raise UpdateFailed(str(err)) from err

    async def async_command(self, command: Awaitable[None]) -> None:
        """Run a command, then refresh the state."""
        try:
            await command
        except SamsungIPAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError("The TV rejected the token; pair again") from err
        except SamsungIPError as err:
            raise HomeAssistantError(f"TV command failed: {err}") from err
        await self.async_request_refresh()
