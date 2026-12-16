"""Picture and sound presets (IP Remote TVs)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import SamsungIPConfigEntry
from .entity import SamsungIPValueEntity, add_when_reported


def _select(key: str, *options: str) -> SelectEntityDescription:
    return SelectEntityDescription(
        key=key,
        translation_key=key,
        options=list(options),
        entity_category=EntityCategory.CONFIG,
    )


# A TV refuses some of these, depending on the signal and what is connected.
# The QA75QN90D ignores a sound mode of "Optimized", so it is not offered; a
# mode that is not listed still shows while the TV reports it.
SELECTS = (
    _select(
        "picture_mode",
        "Eco",
        "Dynamic",
        "Standard",
        "Movie",
        "Natural",
        "HDR+",
        "FilmmakerMode",
    ),
    _select("sound_mode", "Standard", "Amplify"),
    _select("speaker_output", "Internal", "External", "AudioOut/Optical"),
    _select("picture_size", "16:9", "4:3"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the settings this TV reports."""
    add_when_reported(
        entry, async_add_entities, Platform.SELECT, SELECTS, SamsungIPSelect
    )


class SamsungIPSelect(SamsungIPValueEntity, SelectEntity):
    """One picture or sound setting."""

    @property
    def available(self) -> bool:
        """Settings cannot be read or changed while the TV is off."""
        return super().available and self.value is not None

    @property
    def current_option(self) -> str | None:
        """Return the setting; TVs vary in capitalisation."""
        if (value := self.value) is None:
            return None
        known = self.entity_description.options
        return next((o for o in known if o.lower() == str(value).lower()), value)

    @property
    def options(self) -> list[str]:
        """Return the known values, plus the current one if it is new."""
        options = list(self.entity_description.options)
        current = self.current_option
        if current is not None and current not in options:
            options.append(current)
        return options

    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        await self.coordinator.async_command(
            self.coordinator.tv.set_setting(self.entity_description.key, option)
        )
