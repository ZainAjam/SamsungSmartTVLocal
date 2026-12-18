# Local Samsung Smart TV for Home Assistant

Local control, sensors and events for Samsung TVs. No cloud or SmartThings
account. Setup picks one of two methods:

| Method | Used when | Differences |
|---|---|---|
| IP Remote (HTTPS JSON-RPC, 1516 or 1515) | the TV has **IP Remote** | full state, including the current input and picture and sound settings |
| WebSocket (8002) with UPnP (9197) | it does not | current input unknown; power key is a toggle; turn-on needs Wake-on-LAN |

On a TV without IP Remote, enable **Power On with Mobile** and skip the IP Remote
step below. Its apps are netflix, youtube and prime_video, and its remote also
accepts `source` but not `caption`, `dash` or `ambient`.

On the UA43NU7100, turning on uses the power key for about a minute after
turning off and Wake-on-LAN after that. Turning on in that first minute is
unreliable, so leave a couple of minutes between off and on in automations.
Direct input selection does not work on it, so no input list is offered (use the
`source`, arrow and `enter` commands). Where Netflix, YouTube or Prime Video
are installed, they launch and show in the active app sensor; on sets with no
streaming apps installed, those app entities are omitted while power, volume,
mute and remote keys still work.

Samsung does not publish this protocol, so a firmware update can change it.

## TV setup

1. Settings > Connection > Network > Expert Settings > **IP Remote**: on.
2. Give the TV a fixed address in your router.

## Adding TVs

Add the integration once per TV; there is no limit built in. Each gets its own
device and entities. At setup it reads the model and picks:

| Feature | How it is decided |
|---|---|
| Method | IP Remote if the TV answers on 1516 or 1515, else WebSocket |
| Volume level and mute (WebSocket) | the TV's media renderer answers |
| App launch (WebSocket) | which of netflix, youtube, prime_video the TV says are installed |
| Input list | all TVs, except models known not to support it |

Turn the TV on while adding it. Features are detected once; remove and add the
TV again after installing apps. A model that is not listed below is untested,
so some controls may do nothing on it.

## Tested models

| Model | Platform | IP Remote | Tested on the TV |
|---|---|---|---|
| QA75QN90D (2024) | 24_PTM_QTV_T09 | port 1516 | power on/off, volume, mute, HDMI 1-4 and TV, speaker, sound mode, picture mode and adjustments, sensors, events |
| UA43NU7100 (2018) | 18_KANTME_UHD_BASIC | none (only Power On with Mobile); uses WebSocket | power on/off, volume, mute, app launch, active app, sensors, events |

The QA75QN90D accepts remote keys and channel steps, but their effect on screen
has not been checked. Remote keys on the UA43NU7100 are accepted, but their effect on screen has not
been checked.
Record new models in `custom_components/local_samsung_smart_tv/models.py`.

## Install

### With HACS

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/ZainAjam/SamsungSmartTVLocal` with type **Integration**.
3. Download **Local Samsung Smart TV**, then restart Home Assistant.
4. Add **Local Samsung Smart TV** under Settings > Devices & services.

### By hand

Copy `custom_components/local_samsung_smart_tv` into your Home Assistant
`config/custom_components/`, restart, then add the integration.

To pair: turn the TV on, show an HDMI input, close Smart Hub, press Submit and
choose **Allow** on the TV.

The TV keeps **one** token. Pairing anything else (including `scripts/tv.py`)
signs Home Assistant out, and it will ask you to pair again.

## What you get

`media_player`: power, volume, mute, HDMI 1-4 / TV input, play/pause/stop,
channel up/down (next/previous track), and apps:

```yaml
action: media_player.play_media
target: { entity_id: media_player.media_room_samsung_tv }
data: { media_content_type: app, media_content_id: netflix }
```

Apps: netflix, youtube, prime_video, browser, hulu, pandora, vudu. App launch is
not offered on the QA75QN90D, which refuses it.

`remote`: `remote.send_command` with up, down, left, right, enter, back, exit,
home, menu, power, volume_up, volume_down, channel_up, channel_down, play,
pause, stop, fast_forward, rewind, caption, dash, red, green, yellow, blue,
ambient, 0-9 (plus mute, source, hdmi, info on WebSocket TVs).

### Sensors

| Entity | IP Remote | WebSocket |
|---|---|---|
| Screen (binary sensor, on/off) | yes | yes |
| Muted (binary sensor) | yes | if the media renderer answers |
| Volume (%) | yes | if the media renderer answers |
| Input | yes | no |
| Active app | no | if the TV reports any of the apps below |
| Transport state | no | if AVTransport answers |
| Aspect ratio | no | if RenderingControl answers |

Active app is one of `none`, `netflix`, `youtube`, `prime_video`, `disney_plus`,
`apple_tv`, `spotify`, `plex`. The QA75QN90D refuses app queries, so it has no
active app sensor.

### Picture and sound controls (IP Remote only)

- `select`: picture mode, sound mode, speaker output, picture size
- `number`: brightness, contrast, sharpness, color, tint

Each is created once the TV reports that value, so turn the TV on once after
setup. They are unavailable while it is off. The option lists and number ranges
are the commonly used ones; a TV may refuse some.

### Events

`event.<tv name>_activity` fires when a change is seen, whether it came from
Home Assistant or the TV's own remote. Event types: `turned_on`, `turned_off`,
`input_changed`, `app_changed`, `volume_changed`, `mute_changed`,
`picture_mode_changed`, `sound_mode_changed`, `speaker_changed`. All but the
power events carry `from` and `to`. Which ones can fire follows the tables above.

```yaml
triggers:
  - trigger: state
    entity_id: event.media_room_samsung_tv_activity
conditions:
  - condition: state
    entity_id: event.media_room_samsung_tv_activity
    attribute: event_type
    state: turned_on
```

The TV is polled every 10 seconds. An event can be that late, a change that is
undone between two polls is missed, and nothing is reported for the time Home
Assistant could not reach the TV.

In standby only the power state is read, because the TV reports stale values.

### Reporting a new model

Turn the TV on, then on its device page choose **Download diagnostics**. It
contains what the TV reported, with the address, MAC and token removed.

## Development

```sh
python -m unittest discover tests            # client, fake TV, needs openssl
pytest                                       # Home Assistant (Linux/WSL)
python scripts/tv.py <host> pair             # then: status
python scripts/tv.py <host> ws-pair          # TVs without IP Remote
```
