"""The TV as a remote."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SamsungIPConfigEntry
from .entity import SamsungIPEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the remote."""
    async_add_entities([SamsungIPRemote(entry.runtime_data)])


class SamsungIPRemote(SamsungIPEntity, RemoteEntity):
    """Send remote keys."""

    _attr_name = None  # named after the device

    @property
    def is_on(self) -> bool:
        """Return True if the screen is on."""
        return self.coordinator.data.on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Wake the TV."""
        await self.coordinator.async_command(self.coordinator.tv.set_power(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Put the TV in standby."""
        await self.coordinator.async_command(self.coordinator.tv.set_power(False))

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Press one or more keys."""
        commands = list(command)
        if unknown := [c for c in commands if c not in self.coordinator.tv.keys]:
            raise ServiceValidationError(f"Unknown command: {', '.join(unknown)}")
        repeats = kwargs.get(ATTR_NUM_REPEATS, 1)
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)
        for index, name in enumerate(commands * repeats):
            if index:
                await asyncio.sleep(delay)
            await self.coordinator.async_command(
                self.coordinator.tv.send_key(name)
            )
