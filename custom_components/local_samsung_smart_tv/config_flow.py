"""Config flow for Local Samsung Smart TV."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import (
    CONF_HOST,
    CONF_MAC,
    CONF_MODEL,
    CONF_NAME,
    CONF_PORT,
    CONF_TOKEN,
)
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    PORTS,
    SamsungIPAuthError,
    SamsungIPClient,
    SamsungIPConnectionError,
    SamsungIPError,
)
from .const import (
    CONF_APPS,
    CONF_FINGERPRINT,
    CONF_METHOD,
    CONF_PLATFORM_CODE,
    CONF_RENDERER,
    DOMAIN,
    METHOD_IP_REMOTE,
    METHOD_WEBSOCKET,
    WS_APPS,
)
from .models import find_profile
from .ws_api import SamsungWSClient


class SamsungIPConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address, then pair."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialize."""
        self._data: dict[str, Any] = {}

    async def _device_info(self, host: str) -> dict[str, Any]:
        """Read the unauthenticated description most Samsung TVs serve."""
        try:
            async with async_get_clientsession(self.hass).get(
                f"http://{host}:8001/api/v2/",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as response:
                return (await response.json(content_type=None))["device"]
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError):
            return {}

    async def _open_client(self) -> SamsungIPClient:
        """Return a client on the port where the TV answers."""
        profile = find_profile(self._data.get(CONF_MODEL))
        ports = sorted(PORTS, key=lambda p: bool(profile and p != profile.ip_port))
        error: SamsungIPError | None = None
        for port in ports:
            client = SamsungIPClient(self._data[CONF_HOST], port=port)
            try:
                # Without a token the TV refuses this, which proves it is there.
                await client.request("getTVStates", authenticate=False)
            except SamsungIPConnectionError as err:
                error = err
                continue
            except SamsungIPError:
                pass
            return client
        raise error or SamsungIPConnectionError("No IP Remote service")

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the TV address."""
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            info = await self._device_info(host)
            await self.async_set_unique_id(info.get("duid") or host)
            self._abort_if_unique_id_configured(updates={CONF_HOST: host})
            self._data = {
                CONF_HOST: host,
                CONF_NAME: info.get("name") or "Samsung TV",
                CONF_MODEL: info.get("modelName"),
                CONF_MAC: info.get("wifiMac"),
                CONF_PLATFORM_CODE: info.get("model"),
            }
            try:
                await self._open_client()
            except SamsungIPError:
                # No IP Remote. Use the other way if this is a Samsung TV.
                if info:
                    return await self.async_step_pair_websocket()
                return await self.async_step_pair()
            return await self.async_step_pair()

        return self.async_show_form(
            step_id="user", data_schema=vol.Schema({vol.Required(CONF_HOST): str})
        )

    async def async_step_pair(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Request a token once the user is ready at the TV."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                client = await self._open_client()
                await client.pair()
                await client.get_power()
            except SamsungIPAuthError:
                errors["base"] = "not_accepted"
            except SamsungIPError:
                errors["base"] = "cannot_connect"
            else:
                return self._finish(METHOD_IP_REMOTE, client)

        return self.async_show_form(
            step_id="pair", data_schema=vol.Schema({}), errors=errors
        )

    async def async_step_pair_websocket(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pair with a TV that has no IP Remote."""
        errors: dict[str, str] = {}
        if user_input is not None:
            client = SamsungWSClient(self._data[CONF_HOST])
            try:
                await client.pair()
            except SamsungIPAuthError:
                errors["base"] = "not_accepted"
            except SamsungIPError:
                errors["base"] = "cannot_connect_websocket"
            else:
                # The TV is on now, so see what it offers.
                self._data[CONF_RENDERER] = await client.has_renderer()
                self._data[CONF_APPS] = await client.installed_apps(WS_APPS)
                return self._finish(METHOD_WEBSOCKET, client)

        return self.async_show_form(
            step_id="pair_websocket", data_schema=vol.Schema({}), errors=errors
        )

    def _finish(
        self, method: str, client: SamsungIPClient | SamsungWSClient
    ) -> ConfigFlowResult:
        """Create the entry, or update it after pairing again."""
        data = {
            **self._data,
            CONF_METHOD: method,
            CONF_PORT: client.port,
            CONF_TOKEN: client.token,
            CONF_FINGERPRINT: client.fingerprint,
        }
        if self.source == "reauth":
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data=data
            )
        return self.async_create_entry(title=data[CONF_NAME], data=data)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Pair again after the token stopped working."""
        self._data = dict(entry_data)
        if entry_data.get(CONF_METHOD) == METHOD_WEBSOCKET:
            return await self.async_step_pair_websocket()
        return await self.async_step_pair()
