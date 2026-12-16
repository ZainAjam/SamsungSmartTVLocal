# Local Samsung Smart TV for Home Assistant

Local control of Samsung TVs. No cloud or SmartThings account. Setup picks one
of two methods:

| Method | Used when | Differences |
|---|---|---|
| IP Remote (HTTPS JSON-RPC, 1516 or 1515) | the TV has **IP Remote** | full state, including the current input |
| WebSocket (8002) with UPnP (9197) | it does not | current input unknown; power key is a toggle; turn-on needs Wake-on-LAN |

On a TV without IP Remote, enable **Power On with Mobile** and skip the IP Remote
step below. Its apps are netflix, youtube and prime_video, and its remote also
accepts `source` but not `caption`, `dash` or `ambient`.

On the UA43NU7100, turning on uses the power key for about a minute after
turning off and Wake-on-LAN after that. Turning on in that first minute is
unreliable, so leave a couple of minutes between off and on in automations.
Direct input selection does not work on it, so no input list is offered (use the
`source`, arrow and `enter` commands). App launch is untested, and it listed only
e-Manual as an installed app.

Samsung does not publish this protocol, so a firmware update can change it.

## TV setup

1. Settings > Connection > Network > Expert Settings > **IP Remote**: on.
2. Give the TV a fixed address in your router.

## Adding TVs

Add the integration once per TV; there is no limit built in. Each gets its own
`media_player` and `remote`. At setup it reads the model and picks:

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
| QA75QN90D (2024) | 24_PTM_QTV_T09 | port 1516 | power on/off, volume, mute, HDMI 1 and 3, state |
| UA43NU7100 (2018) | 18_KANTME_UHD_BASIC | none (only Power On with Mobile); uses WebSocket | power on/off, volume, mute, state |

App launch, remote keys, channels and playback are not yet tested on any set.
Record new models in `custom_components/local_samsung_smart_tv/models.py`.

## Install

### With HACS

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/ZainAjam/local-samsung-smart-tv` with type **Integration**.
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

Apps: netflix, youtube, prime_video, browser, hulu, pandora, vudu.

`remote`: `remote.send_command` with up, down, left, right, enter, back, exit,
home, menu, power, play, pause, stop, fast_forward, rewind, caption, dash, red,
green, yellow, blue, ambient, 0-9.

In standby only the power state is read, because the TV reports stale values.

## Development

```sh
python -m unittest discover tests            # client, fake TV, needs openssl
pytest                                       # Home Assistant (Linux/WSL)
python scripts/tv.py <host> pair             # then: status
python scripts/tv.py <host> ws-pair          # TVs without IP Remote
```
