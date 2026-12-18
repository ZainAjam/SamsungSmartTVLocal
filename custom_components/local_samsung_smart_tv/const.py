"""Constants for Local Samsung Smart TV."""

DOMAIN = "local_samsung_smart_tv"
CONF_FINGERPRINT = "fingerprint"
CONF_PLATFORM_CODE = "platform_code"
CONF_METHOD = "method"
CONF_RENDERER = "renderer"
CONF_APPS = "apps"
METHOD_IP_REMOTE = "ip_remote"
METHOD_WEBSOCKET = "websocket"
SCAN_INTERVAL_SECONDS = 10

# Home Assistant source name -> protocol value
SOURCES = {
    "TV": "TV",
    "HDMI 1": "HDMI1",
    "HDMI 2": "HDMI2",
    "HDMI 3": "HDMI3",
    "HDMI 4": "HDMI4",
}

# Name accepted by media_player.play_media -> protocol value
APPS = {
    "netflix": "netflix",
    "youtube": "youTube",
    "prime_video": "amazon",
    "browser": "webBrowser",
    "hulu": "hulu",
    "pandora": "pandora",
    "vudu": "vudu",
}

# Apps the active app sensor looks for, with the Tizen ids used over the years
APP_IDS = {
    "netflix": ("3201907018807", "11101200001"),
    "youtube": ("111299001912",),
    "prime_video": ("3201910019365", "3201512006785"),
    "disney_plus": ("3201901017640",),
    "apple_tv": ("3201807016597",),
    "spotify": ("3201606009684",),
    "plex": ("3201512006963",),
}
NO_APP = "none"

# TVState field -> (JSON-RPC method, parameter). IP Remote only.
SETTINGS = {
    "picture_mode": ("pictureModeControl", "pictureMode"),
    "sound_mode": ("soundModeControl", "soundMode"),
    "speaker_output": ("speakerSelectControl", "speakerSelect"),
    "picture_size": ("pictureSizeControl", "pictureSize"),
    "brightness": ("brightnessControl", "brightness"),
    "contrast": ("contrastControl", "contrast"),
    "sharpness": ("sharpnessControl", "sharpness"),
    "color": ("colorControl", "color"),
    "tint": ("tintControl", "tint"),
}

# Speaker names as reported -> as the TV accepts them
SPEAKERS = {
    "internal": "Internal",
    "external": "External",
    "optical": "AudioOut/Optical",
}

# Command accepted by remote.send_command -> protocol value
KEYS = {
    "up": "cursorUp",
    "down": "cursorDn",
    "left": "cursorLeft",
    "right": "cursorRight",
    "enter": "enter",
    "back": "return",
    "exit": "exit",
    "home": "firstScreen",
    "menu": "menu",
    "power": "power",
    "play": "play",
    "pause": "pause",
    "stop": "stop",
    "fast_forward": "fastforward",
    "rewind": "rewind",
    "caption": "caption",
    "dash": "dash",
    "red": "red",
    "green": "green",
    "yellow": "yellow",
    "blue": "blue",
    "ambient": "ambient",
    **{str(n): f"number{n}" for n in range(10)},
}

# The same names for TVs without IP Remote
WS_SOURCES = {
    "TV": "KEY_TV",
    "HDMI 1": "KEY_HDMI1",
    "HDMI 2": "KEY_HDMI2",
    "HDMI 3": "KEY_HDMI3",
    "HDMI 4": "KEY_HDMI4",
}

# Apps that can be launched over WebSocket. Setup keeps the installed ones.
WS_APPS = {name: APP_IDS[name] for name in ("netflix", "youtube", "prime_video")}

WS_KEYS = {
    "up": "KEY_UP",
    "down": "KEY_DOWN",
    "left": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "enter": "KEY_ENTER",
    "back": "KEY_RETURN",
    "exit": "KEY_EXIT",
    "home": "KEY_HOME",
    "menu": "KEY_MENU",
    "source": "KEY_SOURCE",
    "hdmi": "KEY_HDMI",
    "info": "KEY_INFO",
    "power": "KEY_POWER",
    "volume_up": "KEY_VOLUP",
    "volume_down": "KEY_VOLDOWN",
    "mute": "KEY_MUTE",
    "channel_up": "KEY_CHUP",
    "channel_down": "KEY_CHDOWN",
    "play": "KEY_PLAY",
    "pause": "KEY_PAUSE",
    "play_pause": "KEY_PLAY_BACK",
    "stop": "KEY_STOP",
    "fast_forward": "KEY_FF",
    "rewind": "KEY_REWIND",
    "red": "KEY_RED",
    "green": "KEY_GREEN",
    "yellow": "KEY_YELLOW",
    "blue": "KEY_BLUE",
    **{str(n): f"KEY_{n}" for n in range(10)},
}
