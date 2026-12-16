"""Shared entity setup."""

from __future__ import annotations

from homeassistant.const import CONF_MAC, CONF_MODEL, CONF_NAME
from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_PLATFORM_CODE, DOMAIN
from .coordinator import SamsungIPCoordinator


class SamsungIPEntity(CoordinatorEntity[SamsungIPCoordinator]):
    """An entity belonging to the TV device."""

    _attr_has_entity_name = True
    _attr_name = None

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
