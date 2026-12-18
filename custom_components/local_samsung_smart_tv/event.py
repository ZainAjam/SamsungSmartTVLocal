"""Events for changes seen on the TV."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .backends import TVState
from .coordinator import SamsungIPConfigEntry, SamsungIPCoordinator
from .entity import SamsungIPEntity

# TVState field -> event type
CHANGES = {
    "source": "input_changed",
    "app": "app_changed",
    "transport_state": "transport_state_changed",
    "volume": "volume_changed",
    "muted": "mute_changed",
    "picture_mode": "picture_mode_changed",
    "sound_mode": "sound_mode_changed",
    "speaker_output": "speaker_changed",
}


def changes(old: TVState, new: TVState) -> list[tuple[str, dict]]:
    """Return the events that happened between two reads."""
    if old.on != new.on:
        return [("turned_on" if new.on else "turned_off", {})]
    events = []
    for field, event_type in CHANGES.items():
        before, after = getattr(old, field), getattr(new, field)
        # None means not reported, which is not a change.
        if before is not None and after is not None and before != after:
            events.append((event_type, {"from": before, "to": after}))
    return events


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the event entity."""
    async_add_entities([SamsungIPEvent(entry.runtime_data)])


class SamsungIPEvent(SamsungIPEntity, EventEntity):
    """Fires when polling finds a change, whoever made it."""

    _attr_translation_key = "activity"
    _attr_event_types = ["turned_on", "turned_off", *CHANGES.values()]

    def __init__(self, coordinator: SamsungIPCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{self._attr_unique_id}_activity"
        self._last: TVState | None = (
            coordinator.data if coordinator.last_update_success else None
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        if not self.coordinator.last_update_success:
            # What happens while out of contact is not reported late.
            self._last = None
            self.async_write_ha_state()
            return
        old, self._last = self._last, self.coordinator.data
        for event_type, data in changes(old, self._last) if old else []:
            self._trigger_event(event_type, data)
            self.async_write_ha_state()
        self.async_write_ha_state()
