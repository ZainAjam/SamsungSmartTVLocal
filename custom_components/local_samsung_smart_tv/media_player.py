"""The TV as a media player."""

from __future__ import annotations

from typing import Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature as Feature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import NO_APP
from .coordinator import SamsungIPConfigEntry, SamsungIPCoordinator
from .entity import SamsungIPEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SamsungIPConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the media player."""
    async_add_entities([SamsungIPMediaPlayer(entry.runtime_data)])


class SamsungIPMediaPlayer(SamsungIPEntity, MediaPlayerEntity):
    """Power, volume, input, playback keys and apps."""

    _attr_name = None  # named after the device
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_supported_features = (
        Feature.TURN_ON
        | Feature.TURN_OFF
        | Feature.VOLUME_SET
        | Feature.VOLUME_STEP
        | Feature.VOLUME_MUTE
        | Feature.SELECT_SOURCE
        | Feature.PLAY
        | Feature.PAUSE
        | Feature.STOP
        | Feature.NEXT_TRACK
        | Feature.PREVIOUS_TRACK
        | Feature.PLAY_MEDIA
    )

    def __init__(self, coordinator: SamsungIPCoordinator) -> None:
        """Initialize."""
        super().__init__(coordinator)
        self._attr_source_list = list(coordinator.tv.sources)
        if not self._attr_source_list:
            self._attr_supported_features &= ~Feature.SELECT_SOURCE
        if not coordinator.tv.apps:
            self._attr_supported_features &= ~Feature.PLAY_MEDIA
        if not coordinator.tv.renderer:
            self._attr_supported_features &= ~(
                Feature.VOLUME_SET | Feature.VOLUME_MUTE
            )

    @property
    def state(self) -> MediaPlayerState:
        """Return playing, paused, on or off."""
        if not self.coordinator.data.on:
            return MediaPlayerState.OFF
        transport = self.coordinator.data.transport_state
        if transport == "PLAYING":
            return MediaPlayerState.PLAYING
        if transport == "PAUSED_PLAYBACK":
            return MediaPlayerState.PAUSED
        return MediaPlayerState.ON

    @property
    def volume_level(self) -> float | None:
        """Return volume as 0..1."""
        volume = self.coordinator.data.volume
        return None if volume is None else volume / 100

    @property
    def is_volume_muted(self) -> bool | None:
        """Return mute state."""
        return self.coordinator.data.muted

    @property
    def source(self) -> str | None:
        """Return the current input, if the TV can report it."""
        return self.coordinator.data.source

    @property
    def app_name(self) -> str | None:
        """Return the app on screen, if it is a known one."""
        app = self.coordinator.data.app
        return None if app == NO_APP else app

    async def async_turn_on(self) -> None:
        """Wake the TV."""
        await self.coordinator.async_command(self.coordinator.tv.set_power(True))

    async def async_turn_off(self) -> None:
        """Put the TV in standby."""
        await self.coordinator.async_command(self.coordinator.tv.set_power(False))

    async def async_set_volume_level(self, volume: float) -> None:
        """Set volume."""
        await self.coordinator.async_command(
            self.coordinator.tv.set_volume(round(volume * 100))
        )

    async def async_volume_up(self) -> None:
        """Volume up."""
        await self.coordinator.async_command(self.coordinator.tv.volume_step(True))

    async def async_volume_down(self) -> None:
        """Volume down."""
        await self.coordinator.async_command(self.coordinator.tv.volume_step(False))

    async def async_mute_volume(self, mute: bool) -> None:
        """Mute or unmute."""
        await self.coordinator.async_command(self.coordinator.tv.set_mute(mute))

    async def async_select_source(self, source: str) -> None:
        """Change input."""
        if source not in self.coordinator.tv.sources:
            raise ServiceValidationError(f"Unknown source: {source}")
        await self.coordinator.async_command(
            self.coordinator.tv.set_source(source)
        )

    async def _key(self, key: str) -> None:
        await self.coordinator.async_command(self.coordinator.tv.send_key(key))

    async def async_media_play(self) -> None:
        """Play."""
        await self._key("play")

    async def async_media_pause(self) -> None:
        """Pause."""
        await self._key("pause")

    async def async_media_stop(self) -> None:
        """Stop."""
        await self._key("stop")

    async def async_media_next_track(self) -> None:
        """Channel up."""
        await self.coordinator.async_command(self.coordinator.tv.channel_step(True))

    async def async_media_previous_track(self) -> None:
        """Channel down."""
        await self.coordinator.async_command(self.coordinator.tv.channel_step(False))

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Launch an app: media_content_type "app"."""
        apps = self.coordinator.tv.apps
        if media_type != MediaType.APP or media_id not in apps:
            raise ServiceValidationError(
                f"Use media_content_type 'app' with one of: {', '.join(apps)}"
            )
        await self.coordinator.async_command(
            self.coordinator.tv.launch_app(media_id)
        )
