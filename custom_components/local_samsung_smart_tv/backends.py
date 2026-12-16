"""One interface over the two ways of controlling a TV."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging

from .api import (
    SamsungIPClient,
    SamsungIPConnectionError,
    SamsungIPError,
    SamsungIPResponseError,
)
from .const import APPS, KEYS, SOURCES, WS_KEYS, WS_SOURCES
from .ws_api import SamsungWSClient

_LOGGER = logging.getLogger(__name__)

WAKE_TIMEOUT = 90.0
WAKE_INTERVAL = 5.0


@dataclass
class TVState:
    """What the TV last reported. Everything but `on` is unknown in standby."""

    on: bool
    volume: int | None = None
    muted: bool | None = None
    source: str | None = None


class IPRemoteBackend:
    """TVs with the IP Remote service."""

    renderer = True  # volume and mute can be read and set
    sources = SOURCES
    keys = KEYS
    apps = APPS

    def __init__(self, client: SamsungIPClient) -> None:
        """Initialize."""
        self.client = client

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
        mute = states.get("mute")
        current = states.get("inputSource")
        return TVState(
            on=True,
            volume=states.get("volume"),
            muted=None if mute is None else mute == "muteOn",
            source=next((k for k, v in SOURCES.items() if v == current), current),
        )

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

    async def get_state(self) -> TVState:
        """Read the TV."""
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
        return TVState(on=True, volume=volume, muted=muted)

    async def set_power(self, on: bool) -> None:
        # KEY_POWER toggles, so only send it when the state has to change.
        if (await self.get_state()).on == on:
            return
        if not on:
            await self.client.send_key("KEY_POWER")
            return
        # For about a minute after turning off, the network stays up and
        # Wake-on-LAN is ignored, but the power key works. After that only
        # Wake-on-LAN does. Never press the key on a TV that was asleep: it
        # could switch off a screen that Wake-on-LAN is just turning on.
        network_up = await self._network_up()
        key_sent = False
        loop = asyncio.get_running_loop()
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
            if (await self.get_state()).on:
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
