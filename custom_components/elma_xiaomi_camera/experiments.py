"""Explicit per-feature, per-device permission for experimental operations."""

from .models import ACCOUNT_MODELS, MODEL_029A02, MODEL_700SA, MODEL_C01A01

FEATURES = {
    "motion": ACCOUNT_MODELS,
    "original_pan": ACCOUNT_MODELS,
    "presets": (MODEL_700SA,),
    "siren": (MODEL_700SA,),
    "talk": (MODEL_029A02, MODEL_C01A01),
    "outdoor_talk": (MODEL_700SA,),
}

ZOOM_LEVELS = (1, 2.8, 3, 6, 9)


def zoom_key(level):
    """Stable button and overlay names, including the fractional lens step."""
    return "zoom_" + str(level).replace(".", "_")


def permitted(entry, identity, model, feature):
    """Stable enrollment hashes keep permissions off newly discovered devices."""
    if feature not in FEATURES or model not in FEATURES[feature]:
        return False
    values = getattr(entry, "options", {}).get("experimental_" + feature)
    return isinstance(values, (list, tuple)) and identity in values


def enabled(entry, cam, feature):
    return permitted(entry, cam.identity, cam.peer.model, feature)


def talk_enabled(entry, cam):
    """Indoor talk permissions never authorize an outdoor speaker."""
    feature = "outdoor_talk" if cam.peer.model == MODEL_700SA else "talk"
    return enabled(entry, cam, feature)
