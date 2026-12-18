"""One interface over the two ways of controlling a TV."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging

from .api import (
    SamsungIPClient,
    SamsungIPConnectionError,
    SamsungIPError,
    ERR_NO_METHOD,
    ERR_NOT_SUPPORTED,
    SamsungIPResponseError,
)
from .const import (
    APP_IDS,
    APPS,
    KEYS,
    NO_APP,
    SETTINGS,
    SOURCES,
    SPEAKERS,
    WS_KEYS,
    WS_SOURCES,
)
from .ws_api import SamsungWSClient

_LOGGER = logging.getLogger(__name__)

WAKE_TIMEOUT = 90.0
WAKE_INTERVAL = 5.0
# Polls on which to look for apps before deciding the TV reports none.
APP_SEARCHES = 3


@dataclass
class TVState:
    """What the TV last reported. Everything but `on` is unknown in standby."""

    on: bool
    volume: int | None = None
    muted: bool | None = None
    source: str | None = None
    app: str | None = None  # NO_APP when none of the known apps is on screen
    transport_state: str | None = None
    aspect_ratio: str | None = None
    picture_mode: str | None = None
    sound_mode: str | None = None
    speaker_output: str | None = None
    picture_size: str | None = None
    brightness: int | None = None
    contrast: int | None = None
    sharpness: int | None = None
    color: int | None = None
    tint: int | None = None


class AppWatcher:
    """Find which app is on screen, using the unauthenticated REST API.

    Only for TVs without IP Remote: the 2024 QN90D refuses these queries (401,
    after a long delay) even when it is on.
    """

    def __init__(self, rest: SamsungWSClient) -> None:
        """Initialize."""
        self.rest = rest
        self.installed: dict[str, str] = {}
        self._searches = 0

    async def current(self) -> str | None:
        """Return the app on screen. None if this TV reports no apps."""
        if not self.installed and self._searches < APP_SEARCHES:
            self._searches += 1
            self.installed = await self.rest.installed_apps(APP_IDS)
        if not self.installed:
            return None
        for name, app_id in self.installed.items():
            if await self.rest.app_visible(app_id):
                return name
        return NO_APP


class IPRemoteBackend:
    """TVs with the IP Remote service."""

    renderer = True  # volume and mute can be read and set
    sources = SOURCES
    keys = {
        **KEYS,
        "volume_up": "volumeUp",
        "volume_down": "volumeDn",
        "channel_up": "channelUp",
        "channel_down": "channelDn",
    }
    apps = APPS

    def __init__(self, client: SamsungIPClient, app_launch: bool = True) -> None:
        """Initialize."""
        self.client = client
        if not app_launch:
            self.apps = {}
        self._picture_mode: str | None = None
        self.raw: dict[str, dict] = {}  # last replies, for diagnostics
        self._video_states = True  # False once the TV says it has none

    async def get_state(self) -> TVState:
        """Read the TV."""
        if not await self.client.get_power():
            # Standby values are not trustworthy, so do not read them.
            return TVState(on=False)
        try:
            states = await self.client.get_tv_states()
        except SamsungIPResponseError as err:
            # Refused while the TV is still waking.
            _LOGGER.debug("State read refused: %s", err)
            states = {}
        video = await self._get_video_states()
        self.raw = {"getTVStates": states, "getVideoStates": video}
        merged = {**video, **states}
        if speaker := merged.get("speakerSelect"):
            merged["speakerSelect"] = SPEAKERS.get(speaker, speaker)
        # With a menu open some TVs report an internal code, not the mode.
        if str(merged.get("pictureMode", "")).startswith("Gen_"):
            merged["pictureMode"] = self._picture_mode
        self._picture_mode = merged.get("pictureMode")
        mute = merged.get("mute")
        current = merged.get("inputSource")
        return TVState(
            on=True,
            volume=merged.get("volume"),
            muted=None if mute is None else mute == "muteOn",
            source=next((k for k, v in SOURCES.items() if v == current), current),
            **{field: merged.get(key) for field, (_, key) in SETTINGS.items()},
        )

    async def _get_video_states(self) -> dict:
        if not self._video_states:
            return {}
        try:
            return await self.client.get_video_states()
        except SamsungIPResponseError as err:
            if err.code in (ERR_NO_METHOD, ERR_NOT_SUPPORTED):
                self._video_states = False
            _LOGGER.debug("Video state read refused: %s", err)
        except SamsungIPConnectionError as err:
            _LOGGER.debug("Video state read failed: %s", err)
        return {}

    async def set_setting(self, field: str, value: str | int) -> None:
        """Change a picture or sound setting."""
        method, key = SETTINGS[field]
        await self.client.request(method, {key: value})

    async def set_power(self, on: bool) -> None:
        await self.client.set_power(on)

    async def set_volume(self, volume: int) -> None:
        await self.client.set_volume(volume)

    async def volume_step(self, up: bool) -> None:
        await self.client.volume_step(up)

    async def set_mute(self, mute: bool) -> None:
        await self.client.set_mute(mute)

    async def channel_step(self, up: bool) -> None:
        await self.client.channel_step(up)

    async def set_source(self, source: str) -> None:
        await self.client.set_source(self.sources[source])

    async def send_key(self, name: str) -> None:
        if name == "volume_up":
            await self.volume_step(True)
        elif name == "volume_down":
            await self.volume_step(False)
        elif name == "channel_up":
            await self.channel_step(True)
        elif name == "channel_down":
            await self.channel_step(False)
        else:
            await self.client.send_key(self.keys[name])

    async def launch_app(self, name: str) -> None:
        await self.client.launch_app(self.apps[name])


class WebSocketBackend:
    """TVs without IP Remote. The current input cannot be read."""

    keys = WS_KEYS

    def __init__(
        self,
        client: SamsungWSClient,
        direct_input: bool = True,
        renderer: bool = True,
        apps: dict[str, str] | None = None,
    ) -> None:
        """Initialize with what setup found on this TV."""
        self.client = client
        self.sources = WS_SOURCES if direct_input else {}
        self.renderer = renderer
        self.apps = apps or {}
        self.watcher = AppWatcher(client)
        self._turned_off_at: float | None = None

    async def get_state(self) -> TVState:
        """Read the TV."""
        state = await self._read_screen()
        if state.on:
            state.app = await self.watcher.current()
        return state

    async def _read_screen(self) -> TVState:
        """Read power, volume and mute."""
        # On only if both agree: the media renderer keeps answering in standby,
        # and the app query keeps answering while the TV is shutting down.
        if not await self.client.screen_on():
            return TVState(on=False)
        if not self.renderer:
            return TVState(on=True)
        try:
            volume = await self.client.get_volume()
            muted = await self.client.get_mute()
        except SamsungIPConnectionError as err:
            _LOGGER.debug("Media renderer not answering, treating TV as off: %s", err)
            return TVState(on=False)
        transport_state = await self.client.get_transport_state()
        aspect_ratio = await self.client.get_aspect_ratio()
        return TVState(
            on=True,
            volume=volume,
            muted=muted,
            transport_state=transport_state,
            aspect_ratio=aspect_ratio,
        )

    async def set_power(self, on: bool) -> None:
        loop = asyncio.get_running_loop()
        if on and self._turned_off_at is not None:
            # Wait briefly if the TV is still shutting down from a recent off.
            while (
                loop.time() - self._turned_off_at < 15.0
                and (await self._read_screen()).on
            ):
                await asyncio.sleep(WAKE_INTERVAL)
            self._turned_off_at = None

        # KEY_POWER toggles, so only send it when the state has to change.
        if (await self._read_screen()).on == on:
            return
        if not on:
            await self.client.send_key("KEY_POWER")
            self._turned_off_at = loop.time()
            return
        # For about a minute after turning off, the network stays up and
        # Wake-on-LAN is ignored, but the power key works. After that only
        # Wake-on-LAN does. Never press the key on a TV that was asleep: it
        # could switch off a screen that Wake-on-LAN is just turning on.
        network_up = await self._network_up()
        key_sent = False
        deadline = loop.time() + WAKE_TIMEOUT
        while loop.time() < deadline:
            await self.client.wake()
            if network_up and not key_sent:
                try:
                    await self.client.send_key("KEY_POWER")
                    key_sent = True
                except SamsungIPError as err:
                    # In standby the TV can even refuse a good token.
                    _LOGGER.debug("Power key not accepted: %s", err)
            await asyncio.sleep(WAKE_INTERVAL)
            if (await self._read_screen()).on:
                return
        raise SamsungIPConnectionError(
            'The TV did not wake. Check that "Power On with Mobile" is on.'
        )

    async def _network_up(self) -> bool:
        if not self.renderer:
            return await self.client.reachable()
        try:
            await self.client.get_volume()
        except SamsungIPConnectionError:
            return False
        return True

    async def set_volume(self, volume: int) -> None:
        await self.client.set_volume(volume)

    async def volume_step(self, up: bool) -> None:
        await self.client.send_key("KEY_VOLUP" if up else "KEY_VOLDOWN")

    async def set_mute(self, mute: bool) -> None:
        await self.client.set_mute(mute)

    async def channel_step(self, up: bool) -> None:
        await self.client.send_key("KEY_CHUP" if up else "KEY_CHDOWN")

    async def set_source(self, source: str) -> None:
        await self.client.send_key(self.sources[source])

    async def send_key(self, name: str) -> None:
        await self.client.send_key(self.keys[name])

    async def launch_app(self, name: str) -> None:
        await self.client.launch_app(self.apps[name])
