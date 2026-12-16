"""Shared entity setup."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.const import CONF_MAC, CONF_MODEL, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.entity import Entity, EntityDescription
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_PLATFORM_CODE, DOMAIN
from .coordinator import SamsungIPConfigEntry, SamsungIPCoordinator


class SamsungIPEntity(CoordinatorEntity[SamsungIPCoordinator]):
    """An entity belonging to the TV device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SamsungIPCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = entry.unique_id
        mac = entry.data.get(CONF_MAC)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            connections={(CONNECTION_NETWORK_MAC, format_mac(mac))} if mac else set(),
            manufacturer="Samsung",
            model=entry.data.get(CONF_MODEL),
            hw_version=entry.data.get(CONF_PLATFORM_CODE),
            name=entry.data[CONF_NAME],
        )


class SamsungIPValueEntity(SamsungIPEntity):
    """An entity showing one field of the TV state."""

    def __init__(
        self, coordinator: SamsungIPCoordinator, description: EntityDescription
    ) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{self._attr_unique_id}_{description.key}"

    @property
    def value(self):
        """Return the field named by the description key."""
        return getattr(self.coordinator.data, self.entity_description.key)


def add_when_reported(
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
    platform: str,
    descriptions: Iterable[EntityDescription],
    factory: Callable[[SamsungIPCoordinator, EntityDescription], Entity],
) -> None:
    """Add each entity once the TV has reported its value.

    TVs differ in what they report, and report nothing in standby. An entity
    that was added before is added again at once.
    """
    coordinator = entry.runtime_data
    registry = er.async_get(coordinator.hass)
    pending = {description.key: description for description in descriptions}

    @callback
    def _add() -> None:
        ready = [
            key
            for key in pending
            if getattr(coordinator.data, key) is not None
            or registry.async_get_entity_id(platform, DOMAIN, f"{entry.unique_id}_{key}")
        ]
        if ready:
            async_add_entities(
                [factory(coordinator, pending.pop(key)) for key in ready]
            )

    entry.async_on_unload(coordinator.async_add_listener(_add))
    _add()
