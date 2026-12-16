"""Picture adjustments (IP Remote TVs)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberEntityDescription
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SamsungIPConfigEntry
from .entity import SamsungIPValueEntity, add_when_reported


def _number(key: str, minimum: int, maximum: int) -> NumberEntityDescription:
    return NumberEntityDescription(
        key=key,
        translation_key=key,
        native_min_value=minimum,
        native_max_value=maximum,
        native_step=1,
        entity_category=EntityCategory.CONFIG,
    )


# Ranges measured on a QA75QN90D, which refuses values outside them.
NUMBERS = (
    _number("brightness", -5, 5),
    _number("contrast", 0, 50),
    _number("sharpness", 0, 20),
    _number("color", 0, 50),
    _number("tint", -15, 15),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the adjustments this TV reports."""
    add_when_reported(
        entry, async_add_entities, Platform.NUMBER, NUMBERS, SamsungIPNumber
    )


class SamsungIPNumber(SamsungIPValueEntity, NumberEntity):
    """One picture adjustment."""

    @property
    def available(self) -> bool:
        """Adjustments cannot be read or changed while the TV is off."""
        return super().available and self.value is not None

    @property
    def native_value(self) -> int | None:
        """Return the current value."""
        return self.value

    async def async_set_native_value(self, value: float) -> None:
        """Change the value."""
        await self.coordinator.async_command(
            self.coordinator.tv.set_setting(self.entity_description.key, round(value))
        )
