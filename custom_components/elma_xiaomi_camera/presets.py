"""Recall existing, verified CW700S slots without managing the saved list."""

import hashlib
import json

from .models import MODEL_700SA
from .wire.controls import PropertyError


def _unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def _invalid(_):
    raise ValueError


def slots(raw):
    """Keep only a slot number and fingerprint. Reject ambiguous point records."""
    if type(raw) is not str or len(raw) > 8192 or not raw.strip():
        return {}
    try:
        records = json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid)
    except (ValueError, RecursionError):
        return {}
    if type(records) is not list or not 1 <= len(records) <= 3:
        return {}
    found = {}
    for row in records:
        if type(row) is not dict:
            return {}
        index = row.get("idx")
        position = row.get("pos")
        if (
            type(index) is not int
            or index not in (1, 2, 3)
            or index in found
            or type(position) is not list
            or len(position) != 2
            or any(type(v) is not int for v in position)
            or type(row.get("scale", 0)) is not int
        ):
            return {}
        location = (index, position, row.get("scale", 0))
        found[index] = hashlib.sha256(json.dumps(location).encode()).digest()
    return found


async def _property(service, peer, piid, *, recall=None):
    if peer.model != MODEL_700SA:
        raise PropertyError("unsupported_camera")
    row = {"did": peer.did, "siid": 9, "piid": piid}
    if recall is None:
        result = await service.miot(
            "get_properties", {"params": [row], "datasource": 1}
        )
    else:
        result = await service.miot(
            "set_properties", {"params": [{**row, "value": recall}]}, recall=True
        )
    if (
        type(result) is not list
        or len(result) != 1
        or type(result[0]) is not dict
        or any(
            type(result[0].get(k)) is not type(v) or result[0][k] != v
            for k, v in row.items()
        )
        or type(result[0].get("code")) is not int
        or result[0]["code"] != 0
        or "aiid" in result[0]
        or "eiid" in result[0]
    ):
        raise PropertyError("point_reply")
    return result[0].get("value")


async def discover(service, peer):
    return slots(await _property(service, peer, 1))


async def recall(service, cam, stream, index, expected):
    """Require the same position and live session immediately before dispatch."""
    if type(index) is not int or index not in (1, 2, 3) or type(expected) is not bytes:
        raise PropertyError("invalid_point")
    if (await discover(service, cam.peer)).get(index) != expected:
        raise PropertyError("point_changed")
    if cam.hub.control_session() is not stream:
        raise PropertyError("session_changed")
    await _property(service, cam.peer, 2, recall=index)
    active = await _property(service, cam.peer, 2)
    if type(active) is not int or active != index:
        raise PropertyError("point_unconfirmed")
