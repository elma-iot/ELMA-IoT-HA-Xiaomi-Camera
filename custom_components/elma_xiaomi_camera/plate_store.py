"""Private, identity-bound camera calibration managed by Home Assistant."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import stat
from contextlib import asynccontextmanager, suppress

from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .plate_profiles import LIMIT, camera_number, validate_profile

_LOCKS = f"{DOMAIN}.plate_locks"
_EDITING = f"{DOMAIN}.plate_editing"
_INVALID = "Vehicle calibration unavailable, invalid or changed"


@asynccontextmanager
async def edit_guard(hass, identity):
    """Do not queue a calibration edit behind a pending activation or vice versa."""
    busy = hass.data.setdefault(_EDITING, set())
    if identity in busy:
        raise ValueError(_INVALID)
    busy.add(identity)
    try:
        yield
    finally:
        busy.discard(identity)


@asynccontextmanager
async def _locked(hass, identity):
    if type(identity) is not str or not re.fullmatch("[0-9a-f]{64}", identity):
        raise ValueError(_INVALID)
    locks = hass.data.setdefault(_LOCKS, {})
    async with locks.setdefault(identity, asyncio.Lock()):
        try:
            yield Store(
                hass,
                1,
                f"{DOMAIN}.plates.{identity}",
                private=True,
                atomic_writes=True,
                serialize_in_event_loop=False,
            )
        except (
            HomeAssistantError,
            OSError,
            ValueError,
            TypeError,
            LookupError,
            RuntimeError,
            OverflowError,
        ):
            raise ValueError(_INVALID) from None


def _prepare(identity, number, profile, loading):
    """Keep a detached JSON-only copy so a caller cannot mutate a pending write."""
    raw = json.dumps(profile, allow_nan=False, sort_keys=True, separators=(",", ":"))
    if len(raw) > LIMIT:
        raise ValueError(_INVALID)
    clean = json.loads(raw)
    if type(clean) is not dict:
        raise ValueError(_INVALID)
    validate_profile(clean, clean.get("camera") if loading else number)
    # Camera numbers are local labels. The same physical camera can move to a
    # new slot, but a different device at its former slot must never inherit it.
    del clean["camera"]
    content = json.dumps([identity, clean], separators=(",", ":")).encode("ascii")
    digest = hashlib.sha256(content).hexdigest()
    clean["camera"] = number
    return digest, clean


def _present(path):
    """Check metadata only. Store handles all serialization and file contents."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return False
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or not 0 < info.st_size <= LIMIT * 2
        or (os.name == "posix" and info.st_mode & 0o077)
    ):
        raise ValueError(_INVALID)
    return True


async def _load(hass, store, identity, number):
    present = await hass.async_add_executor_job(_present, store.path)
    record = await store.async_load()
    if record is None and not present:
        return None, None
    if (
        type(record) is not dict
        or set(record) != {"identity", "profile"}
        or record["identity"] != identity
    ):
        raise ValueError(_INVALID)
    return await hass.async_add_executor_job(
        _prepare, identity, number, record["profile"], True
    )


async def _commit(store, record):
    if record is None:
        await store.async_remove()
        return
    if store.hass.state is CoreState.stopping:
        # A deferred final write cannot be verified before reporting success.
        raise ValueError(_INVALID)
    await store.async_save(record)
    # HA can log disk write errors without raising them to the caller.
    if await store.async_load() != record:
        raise ValueError(_INVALID)


async def _write(hass, store, record):
    # A cancelled panel request cannot interrupt an executor write. Keep its
    # identity locked until that write finishes, including during removal.
    task = hass.async_create_task(_commit(store, record), "ELMA calibration storage")
    try:
        await asyncio.shield(task)
    except asyncio.CancelledError:
        settled = asyncio.gather(task, return_exceptions=True)
        while not settled.done():
            with suppress(asyncio.CancelledError):
                await asyncio.shield(settled)
        raise


async def async_open(hass, cam):
    """Return the fingerprint and calibration or (None, None) if absent."""
    identity = getattr(cam, "identity", None)
    async with _locked(hass, identity) as store:
        return await _load(hass, store, identity, camera_number(cam))


async def async_save(hass, cam, profile, expected_digest):
    """Create if absent, or replace the exact version reviewed by the caller."""
    identity = getattr(cam, "identity", None)
    async with _locked(hass, identity) as store:
        number = camera_number(cam)
        current, _ = await _load(hass, store, identity, number)
        if current != expected_digest:
            raise ValueError(_INVALID)
        digest, clean = await hass.async_add_executor_job(
            _prepare, identity, number, profile, False
        )
        await _write(hass, store, {"identity": identity, "profile": clean})
        return digest


async def async_delete(hass, cam, expected_digest):
    """Delete only the stored version explicitly selected in the panel."""
    identity = getattr(cam, "identity", None)
    async with _locked(hass, identity) as store:
        current, _ = await _load(hass, store, identity, camera_number(cam))
        if current is None or current != expected_digest:
            raise ValueError(_INVALID)
        await _write(hass, store, None)


async def async_forget(hass, identity):
    """Remove all calibration for a departing camera, even if it is invalid."""
    async with _locked(hass, identity) as store:
        await _write(hass, store, None)
