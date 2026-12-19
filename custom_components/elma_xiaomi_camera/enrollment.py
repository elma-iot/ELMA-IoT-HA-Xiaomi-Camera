"""Append matching, owner-verified devices on reload. Existing bindings survive outages."""

import asyncio
import ipaddress
import logging

from . import account
from .const import DOMAIN, MAX_CAMERAS
from .lan import ProbeError
from .storage import StorageError
from .wire.session import SessionError

_LOGGER = logging.getLogger(__name__)


async def additions(hass, entry, service, records):
    candidates = await account.discover(service, refresh=True)
    reserved = {item["host"] for item in records}
    known = {item["did"] for item in records}
    occupied = set(entry.data.get("excluded", ()))
    for other in hass.config_entries.async_entries(DOMAIN):
        occupied.update(other.data.get("cameras", ()))
        if other.unique_id:
            occupied.add(other.unique_id)
    # Target only verified private inventory addresses. The LAN probe uses
    # TTL 1 and requires the matching camera's exact miIO device number.
    limits = asyncio.Semaphore(3)

    async def verify(c):
        async with limits:
            try:
                checked = await account.bind(hass, candidates, [c.host])
                if checked[0]["did"] == c.peer.did:
                    return checked[0]
            except (SessionError, ProbeError, OSError):
                return None

    eligible = [
        c
        for c in candidates.values()
        if c.host
        and c.host not in reserved
        and c.peer.did not in known
        and account.identity(c.peer.did) not in occupied
        and c.mac
    ]
    eligible.sort(key=lambda c: ipaddress.IPv4Address(c.host))
    checked = await asyncio.gather(
        *(verify(c) for c in eligible[: MAX_CAMERAS - len(records)])
    )
    return [c for c in checked if c]


async def refresh(hass, entry, service, records, store):
    if not entry.options.get("auto_add") or len(records) >= MAX_CAMERAS:
        return records
    try:
        async with asyncio.timeout(25):
            extra = await additions(hass, entry, service, records)
        if not extra:
            return records
        expanded = records + extra
        ids = [account.identity(row["did"]) for row in expanded]
        account.restore(expanded, service.region, ids)
        await store.save(service, expanded)
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, "cameras": ids}
        )
        _LOGGER.info("Enrolled %d newly verified cameras", len(extra))
        return expanded
    except (
        SessionError,
        StorageError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
    ) as exc:
        if account.auth_expired(exc):
            entry.async_start_reauth(hass)
        _LOGGER.warning("Camera discovery unavailable, retaining enrolled devices")
        return records
