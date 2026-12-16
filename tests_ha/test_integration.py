"""Home Assistant tests with a faked TV.

    pip install pytest-homeassistant-custom-component
    pytest tests_ha --asyncio-mode=auto
"""

import asyncio
from unittest.mock import patch

import pytest

from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.local_samsung_smart_tv import api, ws_api
from custom_components.local_samsung_smart_tv.config_flow import SamsungIPConfigFlow
from custom_components.local_samsung_smart_tv.diagnostics import (
    async_get_config_entry_diagnostics,
)

DOMAIN = "local_samsung_smart_tv"
PLAYER = "media_player.media_room_tv"


class FakeTV:
    def __init__(self):
        self.calls = []
        self.power = "powerOn"
        self.error = None
        self.states = {
            "inputSource": "HDMI1",
            "mute": "muteOff",
            "volume": 20,
            "pictureMode": "Movie",
            "speakerSelect": "internal",
        }

    async def request(self, client, method, params=None, **kwargs):
        if self.error:
            raise self.error
        self.calls.append((method, params))
        if method == "createAccessToken":
            return {"AccessToken": "tok"}
        client.fingerprint = client.fingerprint or "ff"
        if method == "powerControl":
            if params:
                self.power = params["power"]
            return {"power": self.power}
        if method == "getTVStates":
            return dict(self.states)
        if method == "getVideoStates":
            return {"brightness": 2, "contrast": 40}
        return {}


@pytest.fixture
def tv():
    fake = FakeTV()

    async def request(client, *args, **kwargs):
        return await fake.request(client, *args, **kwargs)

    async def info(flow, host):
        return {"duid": "uuid:test", "name": "Media Room TV", "modelName": "QA75",
                "wifiMac": "aa:bb:cc:dd:ee:ff"}

    with patch.object(api.SamsungIPClient, "request", request), patch.object(
        SamsungIPConfigFlow, "_device_info", info
    ):
        yield fake


async def setup(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "1.2.3.4"})
    assert result["step_id"] == "pair"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


async def call(hass, domain, service, entity=PLAYER, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)


async def test_flow_entities_and_services(hass: HomeAssistant, tv):
    entry = await setup(hass)
    assert entry.data["token"] == "tok" and entry.data["fingerprint"] == "ff"
    assert entry.data["port"] == 1516

    state = hass.states.get(PLAYER)
    assert state.state == "on"
    assert state.attributes["volume_level"] == 0.2
    assert state.attributes["source"] == "HDMI 1"
    assert state.attributes["is_volume_muted"] is False
    assert hass.states.get("remote.media_room_tv").state == "on"

    await call(hass, "media_player", "volume_set", volume_level=0.35)
    await call(hass, "media_player", "select_source", source="HDMI 2")
    await call(hass, "media_player", "play_media", media_content_type="app", media_content_id="youtube")
    await call(hass, "remote", "send_command", "remote.media_room_tv", command=["home", "back"], delay_secs=0)
    for expected in (
        ("directVolumeControl", {"volume": 35}),
        ("inputSourceControl", {"inputSource": "HDMI2"}),
        ("directAccessControl", {"applicationName": "youTube"}),
        ("remoteKeyControl", {"remoteKey": "firstScreen"}),
        ("remoteKeyControl", {"remoteKey": "return"}),
    ):
        assert expected in tv.calls
    with pytest.raises(ServiceValidationError):
        await call(hass, "remote", "send_command", "remote.media_room_tv", command=["nope"])

    await call(hass, "media_player", "turn_off")
    await asyncio.sleep(1.2)  # the refresh after a command is delayed 1 s
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).state == "off"

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_rejected_token_starts_reauth_and_repairs(hass: HomeAssistant, tv):
    entry = await setup(hass)
    tv.error = api.SamsungIPAuthError("stale")
    with pytest.raises(HomeAssistantError):
        await call(hass, "media_player", "turn_off")
    await asyncio.sleep(1.2)  # the refresh after a command is delayed 1 s
    await hass.async_block_till_done()
    [flow] = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"

    tv.error = None
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert hass.states.get(PLAYER).state == "on"


async def test_pairing_not_accepted(hass: HomeAssistant, tv):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "1.2.3.4"})
    tv.error = api.SamsungIPAuthError("timeout")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "not_accepted"}


async def test_falls_back_to_port_1515(hass: HomeAssistant, tv):
    real = tv.request

    async def only_1515(client, *args, **kwargs):
        if client.port != 1515:
            raise api.SamsungIPConnectionError("refused")
        return await real(client, *args, **kwargs)

    tv.request = only_1515
    entry = await setup(hass)
    assert entry.data["port"] == 1515


async def test_tv_without_ip_remote_uses_websocket(hass: HomeAssistant, tv):
    tv.error = api.SamsungIPConnectionError("closed")  # nothing on 1516 or 1515
    keys, volume = [], {"level": 30, "on": True, "app": None}

    async def pair(client):
        client.token, client.fingerprint = "ws-token", "ee"

    async def send_key(client, key):
        keys.append(key)
        if key == "KEY_POWER":
            volume["on"] = not volume["on"]

    async def get_volume(client):
        if not volume["on"]:
            raise api.SamsungIPConnectionError("asleep")
        return volume["level"]

    async def set_volume(client, level):
        volume["level"] = level

    async def get_mute(client):
        return False

    async def screen_on(client):
        return volume["on"]

    async def installed_apps(client, candidates):
        return {"netflix": "11101200001"}

    async def app_visible(client, app_id):
        return volume["app"] == app_id

    async def has_renderer(client):
        return True

    with patch.multiple(
        ws_api.SamsungWSClient, pair=pair, send_key=send_key,
        get_volume=get_volume, set_volume=set_volume, get_mute=get_mute,
        screen_on=screen_on, installed_apps=installed_apps, has_renderer=has_renderer,
        app_visible=app_visible,
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "1.2.3.4"})
        assert result["step_id"] == "pair_websocket"
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
        assert result["data"]["method"] == "websocket"
        assert result["data"]["apps"] == {"netflix": "11101200001"}
        assert hass.states.get(PLAYER).attributes["volume_level"] == 0.3

        await call(hass, "media_player", "volume_set", volume_level=0.1)
        await call(hass, "media_player", "select_source", source="HDMI 2")
        await call(hass, "media_player", "turn_on")  # already on: no toggle
        await call(hass, "media_player", "turn_off")
        assert keys == ["KEY_HDMI2", "KEY_POWER"]
        await asyncio.sleep(1.2)
        await hass.async_block_till_done()
        assert hass.states.get(PLAYER).state == "off"
        # No local way to read the input or picture settings on these TVs
        assert hass.states.get("sensor.media_room_tv_volume") is not None
        assert hass.states.get("sensor.media_room_tv_active_app") is not None
        assert hass.states.get("sensor.media_room_tv_input") is None
        assert not hass.states.async_entity_ids("select")

        volume["on"] = True
        await refresh(hass, result["result"])
        seen = watch_events(hass)
        volume["app"] = "11101200001"
        await refresh(hass, result["result"])
        assert seen == [("app_changed", "none", "netflix")]
        assert value(hass, "sensor.media_room_tv_active_app") == "netflix"
        assert hass.states.get(PLAYER).attributes["app_name"] == "netflix"
        assert volume["level"] == 10
        assert await hass.config_entries.async_unload(result["result"].entry_id)


async def test_model_without_direct_input_has_no_source_list(hass: HomeAssistant, tv):
    tv.error = api.SamsungIPConnectionError("closed")

    async def info(flow, host):
        return {"duid": "uuid:nu", "name": "Media Room TV", "modelName": "UA43NU7100"}

    async def pair(client):
        client.token, client.fingerprint = "ws-token", "ee"

    async def screen_on(client):
        return False

    async def nothing(client, *args):
        return {}

    async def no_renderer(client):
        return False

    with patch.object(SamsungIPConfigFlow, "_device_info", info), patch.multiple(
        ws_api.SamsungWSClient, pair=pair, screen_on=screen_on,
        installed_apps=nothing, has_renderer=no_renderer,
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "1.2.3.4"})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
        features = hass.states.get(PLAYER).attributes["supported_features"]
        for missing in ("SELECT_SOURCE", "PLAY_MEDIA", "VOLUME_SET", "VOLUME_MUTE"):
            assert not features & MediaPlayerEntityFeature[missing]
        assert features & MediaPlayerEntityFeature.VOLUME_STEP
        assert await hass.config_entries.async_unload(result["result"].entry_id)


async def test_many_tvs_each_get_their_own_features(hass: HomeAssistant, tv):
    """An IP Remote TV and two without it, side by side."""
    infos = {
        "10.0.0.1": {"duid": "uuid:a", "name": "Lounge", "modelName": "QA75QN90DAKXXA"},
        "10.0.0.2": {"duid": "uuid:b", "name": "Bedroom", "modelName": "UA43NU7100"},
        "10.0.0.3": {"duid": "uuid:c", "name": "Study", "modelName": "UNKNOWN123"},
    }
    ip_request = tv.request

    async def request(client, *args, **kwargs):
        if client.host != "10.0.0.1":
            raise api.SamsungIPConnectionError("no IP Remote")
        return await ip_request(client, *args, **kwargs)

    async def info(flow, host):
        return infos[host]

    async def pair(client):
        client.token, client.fingerprint = "t-" + client.host, "ee"

    async def screen_on(client):
        return True

    async def number(client):
        return 5

    async def muted(client):
        return False

    async def apps(client, candidates):
        return {"youtube": "111299001912"} if client.host == "10.0.0.3" else {}

    tv.request = request
    with patch.object(SamsungIPConfigFlow, "_device_info", info), patch.multiple(
        ws_api.SamsungWSClient, pair=pair, screen_on=screen_on, get_volume=number,
        get_mute=muted, installed_apps=apps,
    ):
        entries = []
        for host in infos:
            flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
            flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {"host": host})
            flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {})
            assert flow["type"] is FlowResultType.CREATE_ENTRY
            await hass.async_block_till_done()
            entries.append(flow["result"])

        def has(name, feature):
            state = hass.states.get(f"media_player.{name}")
            return bool(state.attributes["supported_features"] & MediaPlayerEntityFeature[feature])

        assert [e.data["method"] for e in entries] == ["ip_remote", "websocket", "websocket"]
        for name in ("lounge", "bedroom", "study"):
            assert hass.states.get(f"remote.{name}").state == "on"
        assert has("lounge", "SELECT_SOURCE") and not has("lounge", "PLAY_MEDIA")
        assert not has("bedroom", "SELECT_SOURCE") and not has("bedroom", "PLAY_MEDIA")
        assert has("study", "SELECT_SOURCE") and has("study", "PLAY_MEDIA")

        for entry in entries:
            assert await hass.config_entries.async_unload(entry.entry_id)


async def refresh(hass, entry):
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def value(hass, entity_id):
    return hass.states.get(entity_id).state


def watch_events(hass):
    seen = []

    @callback
    def record(event):
        state = event.data["new_state"]
        if state.domain == "event" and (kind := state.attributes.get("event_type")):
            seen.append((kind, state.attributes.get("from"), state.attributes.get("to")))

    hass.bus.async_listen("state_changed", record)
    return seen


async def test_sensors_settings_and_events(hass: HomeAssistant, tv):
    entry = await setup(hass)
    assert value(hass, "binary_sensor.media_room_tv_screen") == "on"
    assert value(hass, "binary_sensor.media_room_tv_muted") == "off"
    assert value(hass, "sensor.media_room_tv_volume") == "20"
    assert value(hass, "sensor.media_room_tv_input") == "HDMI 1"
    assert hass.states.get("sensor.media_room_tv_active_app") is None
    assert value(hass, "select.media_room_tv_picture_mode") == "Movie"
    assert value(hass, "select.media_room_tv_speaker_output") == "Internal"
    assert value(hass, "number.media_room_tv_brightness") == "2"
    # Not reported by this TV, so not created
    assert hass.states.get("select.media_room_tv_sound_mode") is None
    assert hass.states.get("number.media_room_tv_tint") is None

    await call(hass, "select", "select_option", "select.media_room_tv_picture_mode", option="Dynamic")
    await call(hass, "number", "set_value", "number.media_room_tv_brightness", value=-3)
    assert ("pictureModeControl", {"pictureMode": "Dynamic"}) in tv.calls
    assert ("brightnessControl", {"brightness": -3}) in tv.calls
    await refresh(hass, entry)

    seen = watch_events(hass)
    tv.states.update(inputSource="HDMI3", volume=25)
    await refresh(hass, entry)
    assert seen == [
        ("input_changed", "HDMI 1", "HDMI 3"),
        ("volume_changed", 20, 25),
    ]

    seen.clear()
    await refresh(hass, entry)
    assert seen == []  # nothing changed

    tv.power = "powerOff"
    await refresh(hass, entry)
    assert [s[0] for s in seen] == ["turned_off"]
    assert value(hass, "binary_sensor.media_room_tv_screen") == "off"
    assert value(hass, "sensor.media_room_tv_volume") == "unknown"
    assert value(hass, "select.media_room_tv_picture_mode") == "unavailable"
    assert value(hass, "number.media_room_tv_brightness") == "unavailable"

    # Restarted while the TV is off: known entities come back at once.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, "select.media_room_tv_picture_mode") == "unavailable"
    assert value(hass, "sensor.media_room_tv_input") == "unknown"

    seen.clear()
    tv.power = "powerOn"
    await refresh(hass, entry)
    assert [s[0] for s in seen] == ["turned_on"]
    assert value(hass, "select.media_room_tv_picture_mode") == "Movie"
    # An internal code while a menu is open is not a new picture mode
    seen.clear()
    tv.states["pictureMode"] = "Gen_327705"
    await refresh(hass, entry)
    assert value(hass, "select.media_room_tv_picture_mode") == "Movie"
    assert seen == []

    # Reported as "optical", accepted as "AudioOut/Optical"
    tv.states["speakerSelect"] = "optical"
    await refresh(hass, entry)
    assert value(hass, "select.media_room_tv_speaker_output") == "AudioOut/Optical"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_tv_off_at_setup_adds_entities_when_it_turns_on(hass: HomeAssistant, tv):
    tv.power = "powerOff"
    entry = await setup(hass)
    assert value(hass, "binary_sensor.media_room_tv_screen") == "off"
    assert hass.states.get("sensor.media_room_tv_volume") is None

    tv.power = "powerOn"
    await refresh(hass, entry)
    assert value(hass, "sensor.media_room_tv_volume") == "20"
    assert value(hass, "select.media_room_tv_picture_mode") == "Movie"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_video_states_refused(hass: HomeAssistant, tv):
    real = tv.request

    async def refuse(client, method, params=None, **kwargs):
        if method == "getVideoStates":
            tv.calls.append((method, params))
            raise api.SamsungIPResponseError(api.ERR_NO_METHOD, "Method not found")
        return await real(client, method, params, **kwargs)

    tv.request = refuse
    entry = await setup(hass)
    await refresh(hass, entry)
    assert [c[0] for c in tv.calls].count("getVideoStates") == 1
    assert hass.states.get("number.media_room_tv_brightness") is None
    assert value(hass, "sensor.media_room_tv_volume") == "20"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_hide_secrets(hass: HomeAssistant, tv):
    entry = await setup(hass)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["entry"]["token"] == "**REDACTED**"
    assert result["entry"]["host"] == "**REDACTED**"
    assert result["raw"]["getTVStates"]["pictureMode"] == "Movie"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_qn90d_does_not_offer_app_launch(hass: HomeAssistant, tv):
    async def info(flow, host):
        return {"duid": "uuid:qn", "name": "Media Room TV", "modelName": "QA75QN90DAKXXA"}

    with patch.object(SamsungIPConfigFlow, "_device_info", info):
        entry = await setup(hass)
    features = hass.states.get(PLAYER).attributes["supported_features"]
    assert not features & MediaPlayerEntityFeature.PLAY_MEDIA
    assert features & MediaPlayerEntityFeature.SELECT_SOURCE
    assert await hass.config_entries.async_unload(entry.entry_id)
