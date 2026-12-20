"""Explicit per-feature, per-device permission for experimental operations."""

from .models import ACCOUNT_MODELS, MODEL_700SA
from .wire.talk import TALK_MODELS

FEATURES = {
    "motion": ACCOUNT_MODELS,
    "reverse_pan": ACCOUNT_MODELS,
    "presets": (MODEL_700SA,),
    "siren": (MODEL_700SA,),
    "talk": TALK_MODELS,
}


def permitted(entry, identity, model, feature):
    """Stable enrollment hashes keep permissions off newly discovered devices."""
    if feature not in FEATURES or model not in FEATURES[feature]:
        return False
    values = getattr(entry, "options", {}).get("experimental_" + feature)
    return isinstance(values, (list, tuple)) and identity in values


def enabled(entry, cam, feature):
    return permitted(entry, cam.identity, cam.peer.model, feature)
