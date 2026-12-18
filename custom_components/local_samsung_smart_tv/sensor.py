"""Volume, input and active app."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import APP_IDS, NO_APP
from .coordinator import SamsungIPConfigEntry
from .entity import SamsungIPValueEntity, add_when_reported

SENSORS = (
    SensorEntityDescription(
        key="volume",
        translation_key="volume",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(key="source", translation_key="source"),
    SensorEntityDescription(
        key="app",
        translation_key="app",
        device_class=SensorDeviceClass.ENUM,
        options=[NO_APP, *APP_IDS],
    ),
    SensorEntityDescription(
        key="transport_state", translation_key="transport_state"
    ),
    SensorEntityDescription(key="aspect_ratio", translation_key="aspect_ratio"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors this TV reports."""
    add_when_reported(
        entry, async_add_entities, Platform.SENSOR, SENSORS, SamsungIPSensor
    )


class SamsungIPSensor(SamsungIPValueEntity, SensorEntity):
    """One reported value."""

    @property
    def native_value(self) -> str | int | None:
        """Return the value; unknown while the TV is off."""
        return self.value
