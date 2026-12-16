"""Screen power and mute."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SamsungIPConfigEntry
from .entity import SamsungIPValueEntity, add_when_reported

BINARY_SENSORS = (
    BinarySensorEntityDescription(
        key="on", translation_key="screen", device_class=BinarySensorDeviceClass.POWER
    ),
    BinarySensorEntityDescription(key="muted", translation_key="muted"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the binary sensors this TV reports."""
    add_when_reported(
        entry,
        async_add_entities,
        Platform.BINARY_SENSOR,
        BINARY_SENSORS,
        SamsungIPBinarySensor,
    )


class SamsungIPBinarySensor(SamsungIPValueEntity, BinarySensorEntity):
    """One reported flag."""

    @property
    def is_on(self) -> bool | None:
        """Return the flag."""
        return self.value
