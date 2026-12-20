"""Opt-in, installation-wide scheduling for the existing HACS update entity."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store

from . import updates
from .const import DOMAIN, TITLE

_KEY = f"{DOMAIN}.automatic_updates"
_LOGGER = logging.getLogger(__name__)
_ERRORS = (HomeAssistantError, OSError, ValueError, RuntimeError, KeyError)


class _Schedule:
    """One local schedule per Home Assistant instance, shared across hubs."""

    def __init__(self, hass):
        self.hass = hass
        self.store = Store(hass, 1, _KEY, private=True, atomic_writes=True)
        self.lock = asyncio.Lock()
        self.owner = None
        self.cancel = None
        self.last_run = None
        self.enabling = False

    def select(self, owner):
        self.owner = owner
        if owner and self.cancel is None:
            self.cancel = async_track_time_change(
                self.hass, self.run, hour=4, minute=0, second=0
            )
        elif not owner and self.cancel is not None:
            self.cancel()
            self.cancel = None

    async def run(self, now):
        """Never fetch releases or retry in a loop. Only use HACS's own offer."""
        hass = self.hass
        if (
            not self.owner
            or self.lock.locked()
            or self.last_run == now.date()
            or not hass.is_running
            or not any(
                e.state == ConfigEntryState.LOADED and "account" in e.data
                for e in hass.config_entries.async_entries(DOMAIN)
            )
        ):
            return
        self.last_run = now.date()
        owner = self.owner
        try:
            user = await hass.auth.async_get_user(owner)
            if self.owner != owner or self.lock.locked() or not hass.is_running:
                return
            if not user or not user.is_active or not user.is_admin or user.id != owner:
                async with self.lock:
                    self.select(None)
                    await self.store.async_remove()
                _LOGGER.warning(
                    "ELMA automatic updates disabled because administrator access changed"
                )
                return
            if await updates.auto_install(hass, owner):
                persistent_notification.async_create(
                    hass,
                    "HACS installed an ELMA camera update. Restart Home Assistant Core manually when it is safe to interrupt automations.",
                    title=TITLE,
                    notification_id=_KEY,
                )
        except _ERRORS:
            _LOGGER.warning(
                "ELMA could not verify the automatic update. Check HACS before restarting"
            )


async def setup(hass):
    """Restore the preference locally, without asking HACS for an update."""
    if _KEY in hass.data:
        return
    schedule = hass.data[_KEY] = _Schedule(hass)
    try:
        data = await schedule.store.async_load()
        if isinstance(data, dict) and data.get("enabled") is True:
            owner = data.get("admin")
            if type(owner) is str and owner:
                schedule.select(owner)
    except _ERRORS:
        _LOGGER.warning(
            "ELMA automatic update preferences could not be read. Automatic updates are off"
        )


def enabled(hass):
    schedule = hass.data.get(_KEY)
    return bool(schedule and (schedule.owner or schedule.enabling))


def approved(hass, user_id):
    """Reject stale scheduled callbacks when another administrator changes consent."""
    schedule = hass.data.get(_KEY)
    return bool(
        user_id
        and schedule
        and schedule.owner == user_id
        and not schedule.lock.locked()
    )


async def configure(hass, user_id, enabled):
    """Only an active administrator may opt in. Saving never reloads cameras."""
    schedule = hass.data.get(_KEY)
    if not schedule or not user_id or type(enabled) is not bool:
        return False
    async with schedule.lock:
        if updates.admin_id() != user_id:
            return False
        try:
            if enabled:
                if not updates.managed(hass):
                    return False
                schedule.enabling = True
                record = {"enabled": True, "admin": user_id}
                await schedule.store.async_save(record)
                # HA Store can log a write error without raising it to the caller.
                if await schedule.store.async_load() != record:
                    return False
                schedule.select(user_id)
            else:
                await schedule.store.async_remove()
                schedule.select(None)
        except _ERRORS:
            _LOGGER.warning("ELMA automatic update preferences could not be saved")
            return False
        finally:
            schedule.enabling = False
    return True


async def remove(hass, entry):
    """Clear consent when the last account is removed, even if disabled."""
    if any(
        e.entry_id != entry.entry_id and "account" in e.data
        for e in hass.config_entries.async_entries(DOMAIN)
    ):
        return
    schedule = hass.data.get(_KEY) or _Schedule(hass)
    async with schedule.lock:
        schedule.select(None)
        await schedule.store.async_remove()
