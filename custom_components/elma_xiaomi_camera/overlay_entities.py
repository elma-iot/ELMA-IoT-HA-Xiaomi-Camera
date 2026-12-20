"""Resolve Lovelace controls by registry identity, never by matching names."""

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.helpers.event import (
    async_track_device_registry_updated_event,
    async_track_state_change_event,
)

from .const import DOMAIN
from .experiments import ZOOM_LEVELS, enabled, zoom_key
from .models import ACCOUNT_MODELS, MODEL_700SA


def _controls(entry, cam):
    """Yield card key, HA domain and stable integration unique ID suffix."""
    if cam.peer.model not in ACCOUNT_MODELS:
        return
    yield "night_vision", "select", "night_mode"
    if enabled(entry, cam, "motion"):
        for key in ("left", "right", "up", "down", "stop"):
            yield key, "button", f"ptz_{key}"
        if cam.peer.model == MODEL_700SA:
            for level in ZOOM_LEVELS:
                key = zoom_key(level)
                yield key, "button", key
    if cam.peer.model == MODEL_700SA:
        yield "spotlight", "switch", "fill_light_enabled"
        yield "brightness", "number", "fill_light_brightness"
        if enabled(entry, cam, "siren"):
            yield "siren", "siren", "audible_alarm"
        if enabled(entry, cam, "presets"):
            for slot in range(1, 4):
                yield f"preset_{slot}", "button", f"preset_{slot}"


class OverlayEntities:
    """Observe current local registry and state changes without polling cameras."""

    def __init__(self, camera, binding):
        self.camera = camera
        self.cam = binding
        self.entry = camera.platform.config_entry
        self.hass = camera.hass
        self.registry = er.async_get(self.hass)
        self.device_id = camera.registry_entry.device_id
        self._watched = set()
        self._unsub = None
        self._pending = None
        self._closed = False
        self.controls = {}
        camera.async_on_remove(self._close)
        camera.async_on_remove(
            self.hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED, self._registry_changed
            )
        )
        if self.device_id:
            camera.async_on_remove(
                async_track_device_registry_updated_event(
                    self.hass, self.device_id, self._schedule
                )
            )
        self.refresh()

    @callback
    def _registry_changed(self, event):
        data = event.data
        previous = data.get("old_entity_id", data["entity_id"])
        row = self.registry.async_get(data["entity_id"])
        if (
            previous == self.camera.entity_id
            or previous in self._watched
            or (row and row.device_id == self.device_id and row.platform == DOMAIN)
        ):
            self._schedule(event)

    @callback
    def _schedule(self, event):
        # Group registration bursts and let HA finish renaming/adding entities.
        if not self._closed and self._pending is None:
            self._pending = self.hass.loop.call_soon(self._update)

    def _update(self):
        self._pending = None
        if not self._closed and self.refresh():
            self.camera.async_write_ha_state()

    def _matches(self, row, domain, uid):
        return (
            row is not None
            and row.domain == domain
            and row.platform == DOMAIN
            and row.config_entry_id == self.entry.entry_id
            and row.device_id == self.device_id
            and row.unique_id == uid
            and not row.disabled
        )

    def _resolve(self, watch):
        entry = self.entry
        cam = self.cam
        if not self.device_id:
            return {}
        device = dr.async_get(self.hass).async_get(self.device_id)
        if (
            not device
            or device.disabled
            or (DOMAIN, cam.identity) not in device.identifiers
            or device.config_entry_id != entry.entry_id
            or device.model != cam.peer.model
            or not self._matches(
                self.registry.async_get(self.camera.entity_id),
                "camera",
                f"{cam.identity}_primary",
            )
        ):
            return {}
        # A registry row can outlive an unloaded platform or an empty preset slot.
        live = {
            p.domain: p.entities
            for p in async_get_platforms(self.hass, DOMAIN)
            if p.config_entry is entry
        }
        result = {}
        for key, domain, suffix in _controls(entry, cam):
            uid = f"{cam.identity}_{suffix}"
            eid = self.registry.async_get_entity_id(domain, DOMAIN, uid)
            if not eid or not self._matches(self.registry.async_get(eid), domain, uid):
                continue
            watch.add(eid)
            entity = live.get(domain, {}).get(eid)
            state = self.hass.states.get(eid)
            if (
                entity is not None
                and entity.unique_id == uid
                and entity.entity_id == eid
                and state is not None
                and state.state != STATE_UNAVAILABLE
            ):
                # A never-pressed button normally has the state "unknown".
                result[key] = eid
        return result

    def refresh(self):
        watch = set()
        current = self._resolve(watch)
        if watch != self._watched:
            if self._unsub:
                self._unsub()
            self._watched = watch
            self._unsub = (
                async_track_state_change_event(self.hass, watch, self._schedule)
                if watch
                else None
            )
        if current == self.controls:
            return False
        self.controls = current
        return True

    def _close(self):
        self._closed = True
        if self._pending:
            self._pending.cancel()
        if self._unsub:
            self._unsub()
        self.controls = {}
