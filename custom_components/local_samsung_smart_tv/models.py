"""What is known about IP Remote on specific TV models.

Add an entry after testing a set. "verified" lists only what was actually
exercised on that model. Models that are not listed get every feature.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelProfile:
    """IP Remote capabilities of one model family."""

    model: str  # modelName from http://<tv>:8001/api/v2/
    platform: str  # "model" from the same page
    ip_port: int | None  # None: no IP Remote, so the WebSocket method is used
    verified: tuple[str, ...] = ()
    notes: str = ""
    direct_input: bool = True  # False: the HDMI keys do nothing
    app_launch: bool = True  # False: every local way of starting an app fails


PROFILES = (
    ModelProfile(
        model="QA75QN90DAKXXA",
        platform="24_PTM_QTV_T09",
        ip_port=1516,
        verified=(
            "power_on",
            "power_off",
            "volume_set",
            "volume_step",
            "mute",
            "input_hdmi1",
            "input_hdmi2",
            "input_hdmi3",
            "input_hdmi4",
            "input_tv",
            "speaker_output",
            "sound_mode",
            "picture_mode",
            "picture_size",
            "brightness",
            "contrast",
            "sharpness",
            "color",
            "tint",
            "state",
        ),
        notes=(
            "Wakes from standby in about 2 s. Standby state values are stale. "
            "directAccessControl refuses apps and port 8001 answers 401. "
            "Sound mode Optimized is ignored; External speaker is refused with "
            "none connected; Natural and HDR+ picture modes were refused. "
            "While a menu is open the picture mode can read as a Gen_ code."
        ),
        app_launch=False,
    ),
    ModelProfile(
        model="UA43NU7100",
        platform="18_KANTME_UHD_BASIC",
        ip_port=None,
        verified=(
            "power_on",
            "power_off",
            "volume_set",
            "volume_step",
            "mute",
            "app_launch",
            "active_app",
            "state",
        ),
        notes=(
            "No IP Remote (only Power On with Mobile), so uses the WebSocket method. "
            "For about a minute after turning off, the network stays up and "
            "Wake-on-LAN is ignored and the power key is needed. "
            "Volume/mute work via UPnP (9197) and KEY_VOLUP/KEY_VOLDOWN (8002). "
            "When streaming apps are installed, Netflix, YouTube and Prime Video "
            "launch and are reported as the active app; sets without those apps "
            "only report e-Manual (used for standby detection). KEY_HDMI1 and "
            "KEY_HDMI2 do nothing, and KEY_HDMI only shows something on screen."
        ),
        direct_input=False,
    ),
)


def find_profile(model: str | None) -> ModelProfile | None:
    """Match a reported model name, ignoring the regional suffix."""
    if not model:
        return None
    return next((p for p in PROFILES if model.startswith(p.model)), None)
