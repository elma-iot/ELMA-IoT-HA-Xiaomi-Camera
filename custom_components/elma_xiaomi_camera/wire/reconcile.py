"""Compare owner and LAN evidence inside one authorized regional session."""

import hashlib
import re
import secrets
from dataclasses import dataclass

from .binding import _mac
from .cloud import CloudError
from .consumer import select_peer
from .session import SessionError


@dataclass(frozen=True, repr=False, slots=True)
class Anchor:
    """Optional one-run comparison with a previously matched HA ownership record."""

    salt: bytes
    digest: bytes

    def matches(self, selection, uid, region):
        # The digest exists only in RAM. It is neither an access token nor proof of ownership.
        data = f"{region}|{selection.did}|{selection.mac.hex()}|{uid}".encode("ascii")
        return secrets.compare_digest(
            hashlib.sha256(self.salt + data).digest(), self.digest
        )


def _number(value):
    if type(value) in (int, str) and re.fullmatch("[1-9][0-9]{0,19}", str(value)):
        return str(value)
    return None


def _homes(info, pins, owner):
    """Only retain membership categories for the selected devices."""
    flags = {p.did: set() for p in pins}
    for name in ("homelist", "share_home_list"):
        rows = info.get(name) or []
        if type(rows) is not list or len(rows) > 500:
            raise CloudError("homes", "invalid_homes")
        for row in rows:
            if type(row) is not dict:
                continue
            uid = _number(row.get("uid"))
            rooms = row.get("roomlist") or []
            if type(rooms) is not list or len(rooms) > 1024:
                raise CloudError("homes", "invalid_rooms")
            for room in [row, *rooms]:
                ids = room.get("dids") if type(room) is dict else None
                if type(ids) is list:
                    for did in ids:
                        did = _number(did)
                        if did in flags:
                            flags[did].add(
                                "shared"
                                if name == "share_home_list" or (uid and uid != owner)
                                else ("own" if uid == owner else "unknown")
                            )
    return flags


def _rows(page, pins, emit, source):
    rows = page.get("list")
    if not isinstance(rows, list):
        emit(
            "inventory_shape",
            source=source,
            shape="missing"
            if "list" not in page
            else ("null" if rows is None else "invalid"),
        )
        return {}
    if len(rows) > 1024:
        raise CloudError(source, "oversized_list")
    emit(
        "inventory_shape",
        source=source,
        shape="nonempty" if rows else "empty",
        more=page.get("has_more") is True,
    )
    matches = {}
    for row in rows:
        if type(row) is not dict:
            continue
        did = _number(row.get("did"))
        mac = _mac(row.get("mac"))
        for pin in pins:
            if did != pin.did and mac != pin.mac:
                continue
            # Never substitute a different account device solely because of an IP or MAC.
            if did != pin.did or (mac and mac != pin.mac) or did in matches:
                raise CloudError("binding", "conflicting_metadata")
            extra = row.get("extra")
            other = row.get("owner")
            matches[did] = {
                "did": did,
                "model": row.get("model"),
                "uid": _number(row.get("uid")),
                "owner": _number(other.get("userid"))
                if isinstance(other, dict)
                else None,
                "shared": row.get("isShared") is True,
                "localip": row.get("localip"),
                "mac": mac,
                "online": row.get("isOnline"),
                "fw_version": row.get("fw_version")
                or (extra.get("fw_version") if isinstance(extra, dict) else None),
            }
    return matches


def _evaluate(pin, rows, owner, homes, region):
    if not rows:
        return None, "not_listed", None
    uid = {item[k] for item in rows for k in ("uid", "owner") if item[k]}
    models = {r["model"] for r in rows if type(r["model"]) is str}
    if len(models) != 1:
        return None, "conflicting_metadata", None
    if (
        "shared" in homes
        or any(r["shared"] for r in rows)
        or any(r["owner"] and r["owner"] != owner for r in rows)
        or (uid and owner not in uid)
    ):
        return None, "other_owner_or_shared", None
    if uid != {owner}:
        return None, "owner_unconfirmed", None
    if not any(r["mac"] == pin.mac or r["localip"] == pin.host for r in rows):
        return None, "address_unconfirmed", None
    row = dict(rows[0], localip=pin.host)
    try:
        peer = select_peer({"list": [row]}, region, pin.did, pin.host)
    except SessionError:
        return None, "unsupported_model", None
    online = {r["online"] for r in rows if type(r["online"]) is bool}
    state = next(iter(online)) if len(online) == 1 else None
    if False in online:
        return peer, "offline_or_conflicting", state
    return peer, "owner_match", state


async def reconcile(service, pins, emit, anchor=None):
    """Fail closed before signing if the owner, device or context is unverified."""
    owner = _number(service._owner)
    if owner is None or not service._cookie or not service._secret:
        raise CloudError("service", "identity")
    region = service.region
    initial = (service._owner, service._cookie, service._secret)

    def verify():
        if region != service.region or initial != (
            service._owner,
            service._cookie,
            service._secret,
        ):
            raise CloudError("service", "changed_context")

    prior = anchor.matches(pins[1], owner, region) if anchor else None
    emit("prior_owner", camera=2, matched=prior)
    # The second address is the previously identified 700sa.
    ordered = (pins[1], pins[0])
    first = _rows(await service.inventory(), ordered, emit, "inventory")
    verify()
    extra = {}
    if len(first) < len(ordered):
        extra = _rows(await service.devices(), ordered, emit, "devices")
        verify()
    homes = _homes(await service.homes(), ordered, owner)
    verify()
    targets = []
    for number, pin in zip((2, 1), ordered, strict=True):
        memberships = homes[pin.did]
        rows = [source[pin.did] for source in (first, extra) if pin.did in source]
        peer, reason, online = _evaluate(pin, rows, owner, memberships, region)
        emit(
            "membership",
            camera=number,
            region=region,
            listed=bool(rows),
            home=next(iter(memberships))
            if len(memberships) == 1
            else ("unknown" if not memberships else "multiple"),
            relation=reason,
            online=online,
            model=peer.model if peer else None,
            firmware=peer.firmware if peer else None,
        )
        if reason != "owner_match":
            emit(
                "failure",
                camera=number,
                phase="binding",
                reason=reason,
            )
        else:
            targets.append((number, pin.host, peer))
    return targets, verify
