"""Camera enrollment and the two reviewed CW700S MIoT v1 schemas.

The transport must authenticate the peer and correlate requests before calling
these functions. A successful read establishes neither write access nor media
support. See docs/official-interfaces.md for the schema evidence and omissions.
"""

import re
from collections.abc import Callable

MODEL_700SA = "isa.camera.700sa"
MODEL_HLZOOM = "isa.camera.hlzoom"
MODEL_029A02 = "chuangmi.camera.029a02"
MODEL_C01A01 = "xiaomi.camera.c01a01"
# Media enrollment confers no MIoT property or action permissions.
ACCOUNT_MODELS = (MODEL_700SA, MODEL_029A02, MODEL_C01A01)
_URNS = {
    MODEL_700SA: "urn:miot-spec-v2:device:camera:0000A01C:isa-700sa:1",
    MODEL_HLZOOM: "urn:miot-spec-v2:device:camera:0000A01C:isa-hlzoom:1",
}
SUPPORTED_MODELS = tuple(_URNS)
_FIRMWARE = re.compile(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,4}(?:_[0-9]{1,6})?")
_DEVICE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_MAX_RESULTS = 256
_Key = tuple[int, int]
_Value = bool | int | str
_Decoder = Callable[[object], _Value | None]


def model_identifier(value: object) -> str | None:
    """Accept only an exact MIoT identifier, never a product or friendly name."""
    return value if isinstance(value, str) and value in SUPPORTED_MODELS else None


def sanitize_firmware(value: object) -> str | None:
    """Keep only a complete numeric camera version, optionally with build ID."""
    return value if isinstance(value, str) and _FIRMWARE.fullmatch(value) else None


def released_urn(model: object) -> str | None:
    """Return the reviewed schema for comparison with the device inventory."""
    identifier = model_identifier(model)
    return _URNS.get(identifier) if identifier else None


def _boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _number(low: int, high: int, step: int = 1) -> _Decoder:
    def decode(value: object) -> int | None:
        if type(value) is int and low <= value <= high and (value - low) % step == 0:
            return value
        return None

    return decode


def _choice(*labels: str) -> _Decoder:
    def decode(value: object) -> str | None:
        if type(value) is int and 0 <= value < len(labels):
            return labels[value]
        return None

    return decode


# Only reviewed readable fields. Omit identifiers, arbitrary strings, private
# locations, schedules, opaque vendor parameters and partner session fields.
_COMMON: dict[_Key, tuple[str, _Decoder]] = {
    (1, 2): ("model", model_identifier),
    (1, 4): ("firmware", sanitize_firmware),
    (2, 1): ("camera_enabled", _boolean),
    (2, 4): ("timestamp_enabled", _boolean),
    (2, 7): ("recording_mode", _choice("off", "motion", "continuous")),
    (2, 8): ("motion_tracking_enabled", _boolean),
    (3, 1): ("indicator_enabled", _boolean),
    (4, 1): ("card_status_code", _number(0, 9)),
    (4, 2): ("card_total_raw", _number(0, 268435456)),
    (4, 3): ("card_free_raw", _number(0, 268435456)),
    (4, 4): ("card_used_raw", _number(0, 268435456)),
    (5, 1): ("motion_detection_enabled", _boolean),
    (5, 2): ("alarm_interval_minutes", _number(1, 30)),
    (5, 3): ("detection_sensitivity", _number(1, 3)),
    (6, 10): ("audible_alarm_enabled", _boolean),
    (6, 11): ("fill_light_brightness", _number(0, 100)),
    (6, 16): ("fill_light_enabled", _boolean),
    (6, 17): ("night_vision_active", _boolean),
    (7, 1): ("talk_mode", _choice("two_way", "one_way")),
    (10, 1): ("cruise_enabled", _boolean),
    (13, 4): ("human_detection_enabled", _boolean),
    (13, 5): ("movement_detection_enabled", _boolean),
}
_PROPERTIES = {
    MODEL_700SA: {
        **_COMMON,
        (2, 2): ("rotation_degrees", _number(0, 270, 90)),
        (2, 3): (
            "night_mode",
            _choice("off", "on", "auto", "auto_color", "color", "auto_smart_color"),
        ),
        (2, 10): ("human_tracking_enabled", _boolean),
        (2, 11): ("ai_frame_enabled", _boolean),
        (2, 12): ("distortion_correction_enabled", _boolean),
        (9, 2): ("active_favorite", _number(0, 64)),
        (10, 2): ("cruise_cycle_minutes", _number(0, 1440)),
        (10, 6): ("cruise_mode", _choice("panoramic", "fixed_point")),
        (17, 1): ("region_masking_enabled", _boolean),
    },
    MODEL_HLZOOM: {
        **_COMMON,
        (2, 2): ("rotation_degrees", _number(0, 360, 180)),
        (6, 23): ("zoom_ratio_raw", _number(10, 90)),
        (6, 24): ("night_mode", _choice("off", "on", "auto")),
    },
}

_COMMON_EVENTS = {
    1: "motion",
    2: "person_motion",
    3: "vehicle_detected",
    4: "person_near_vehicle",
    8: "zone_entered",
    9: "zone_exited",
    10: "timelapse_finished",
}
_EVENTS = {
    MODEL_700SA: {
        6: {
            **_COMMON_EVENTS,
            5: "infrared_on",
            6: "infrared_off",
            7: "sound_light_alarm",
        }
    },
    MODEL_HLZOOM: {8: _COMMON_EVENTS},
}


def _profile(model: object, urn: object) -> str | None:
    identifier = model_identifier(model)
    if identifier and isinstance(urn, str) and urn == _URNS[identifier]:
        return identifier
    return None


def readable_properties(model: object, urn: object) -> tuple[_Key, ...]:
    """Return candidate (service, property) pairs only for a matched schema."""
    profile = _profile(model, urn)
    return tuple(sorted(_PROPERTIES[profile])) if profile else ()


def _matches(record: object, did: object) -> bool:
    return (
        isinstance(did, str)
        and _DEVICE_ID.fullmatch(did) is not None
        and isinstance(record, dict)
        and record.get("did") == did
        and type(record.get("siid")) is int
        and "aiid" not in record
    )


def discover_capabilities(
    model: object, urn: object, did: object, replies: object
) -> dict[str, _Value]:
    """Validate a bounded MIoT property result list for one selected camera.

    Unknown, failed and duplicate reads confer no capability. A conflicting
    model invalidates the whole sample, even if other values appear plausible.
    """
    profile = _profile(model, urn)
    if not profile or not isinstance(replies, list) or len(replies) > _MAX_RESULTS:
        return {}

    properties = _PROPERTIES[profile]
    seen: set[_Key] = set()
    observed: dict[str, _Value] = {}
    for row in replies:
        if not _matches(row, did) or "eiid" in row or type(row.get("piid")) is not int:
            continue
        key = row["siid"], row["piid"]
        if key not in properties:
            continue
        name, decode = properties[key]
        if key in seen:
            if name == "model":
                return {}
            observed.pop(name, None)
            continue
        seen.add(key)
        if type(row.get("code")) is not int or row["code"] != 0:
            continue
        value = decode(row.get("value"))
        if name == "model" and value != profile:
            return {}
        if value is not None:
            observed[name] = value
    return observed


def event_name(model: object, urn: object, did: object, event: object) -> str | None:
    """Recognize reviewed transient events without retaining payloads or state."""
    profile = _profile(model, urn)
    if not profile or not isinstance(event, dict) or not _matches(event, did):
        return None
    code = event.get("code", 0)
    if (
        "piid" in event
        or "value" in event
        or type(event.get("eiid")) is not int
        or type(code) is not int
        or code != 0
        or event.get("arguments", []) != []
    ):
        return None
    return _EVENTS[profile].get(event["siid"], {}).get(event["eiid"])
