"""Opt-in, local arrival notifications for fixed, enrolled camera views."""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress

from homeassistant.components.event import EventEntity
from homeassistant.core import callback

from . import plate_profiles
from .entity import camera_device
from .models import MODEL_700SA
from .pictures import VideoDecoder
from .plate_approach import Approach

PARALLEL_UPDATES = 0
_MAX_AGE = 0.5
_PERIOD = 0.24
_COOLDOWN = 30.0


async def async_setup_entry(hass, entry, async_add_entities):
    """A discovered camera never inherits another camera's monitoring permission."""
    selected = entry.options.get("plate_monitoring")
    if not isinstance(selected, dict) or not selected or "account" not in entry.data:
        return
    cooldown = {}
    entities = []
    for cam in entry.runtime_data.cameras:
        if (
            cam.identity not in selected
            or cam.peer.model != MODEL_700SA
            or cam.hub is None
        ):
            continue
        settings = selected[cam.identity]
        policy = None
        try:
            digest, profile = await plate_profiles.async_read(hass, cam)
            policy = ArrivalPolicy(settings, digest, profile, cooldown)
        except ValueError:
            # Keep the entity visibly unavailable until recalibrated and reloaded.
            pass
        entities.append(VehicleArrival(entry, cam, policy))
    if entities:
        async_add_entities(entities)


class ArrivalPolicy:
    """Filter identity only after matching against all enrolled vehicles."""

    def __init__(self, settings, digest, profile, cooldown):
        if (
            not isinstance(settings, dict)
            or set(settings) != {"profile", "vehicles", "side"}
            or settings["profile"] != digest
        ):
            raise ValueError("Invalid arrival settings")
        vehicles = settings["vehicles"]
        if (
            not isinstance(vehicles, (list, tuple))
            or not 1 <= len(vehicles) <= 16
            or any(type(v) is not str or v not in profile["vehicles"] for v in vehicles)
            or len(set(vehicles)) != len(vehicles)
        ):
            raise ValueError("Invalid vehicle selection")
        self._selected = frozenset(vehicles)
        self._digest = digest
        self._side = settings["side"]
        self._cooldown = cooldown
        self.profile = profile
        self._lane = Approach(
            settings["side"], tuple(profile["outside"]), tuple(profile["approach"])
        )
        self.reset()

    def approved(self, settings):
        """Reject stale work immediately while Core is reloading changed options."""
        if not isinstance(settings, dict) or set(settings) != {
            "profile",
            "vehicles",
            "side",
        }:
            return False
        vehicles = settings["vehicles"]
        return (
            settings["profile"] == self._digest
            and settings["side"] == self._side
            and isinstance(vehicles, (list, tuple))
            and len(vehicles) == len(self._selected)
            and all(type(v) is str for v in vehicles)
            and frozenset(vehicles) == self._selected
        )

    def reset(self):
        self._lane.reset()

    def observe(self, now, observation):
        if observation is not None and observation[0] not in self._selected:
            self.reset()
            return None
        result = self._lane.observe(now, observation)
        if result is None:
            return None
        alias, side = result
        if self._cooldown.get(alias, 0) > now:
            return None
        self._cooldown[alias] = now + _COOLDOWN
        event = "vehicle_arrival" if side == "view" else f"{side}_arrival"
        return event, {"vehicle": alias}


def _process(decoder, frame, generation, profile, sample):
    """Sequential decoding and analysis run entirely on the executor."""
    images = decoder.decode(frame, generation)
    if not images or not sample:
        return None
    from . import plate_vision

    gray = images[-1].to_ndarray(format="gray")
    if not plate_profiles.scene_matches(gray, profile):
        return False, None
    return True, plate_vision.match(gray, profile["region"], profile["vehicles"])


class VehicleArrival(EventEntity):
    """Publish a direction and a non-identifying slot, never a plate or frame."""

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_name = "Vehicle arrival"
    _attr_icon = "mdi:car"
    _attr_available = False

    def __init__(self, entry, cam, policy):
        self._attr_event_types = ["vehicle_arrival", "front_arrival", "rear_arrival"]
        self._entry = entry
        self._cam = cam
        self._policy = policy
        self._attr_device_info = camera_device(cam)
        self._attr_unique_id = f"{cam.identity}_vehicle_arrival"
        self._worker = None
        self._removed = False
        self._stopping_for_controls = False

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if self._policy and self._cam.controls is not None:
            self.async_on_remove(self._cam.controls.async_add_listener(self._sync))
            self._sync()

    async def async_will_remove_from_hass(self):
        self._removed = True
        if self._worker:
            task = self._worker
            if not task.cancelling():
                task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await super().async_will_remove_from_hass()

    @callback
    def _allowed(self):
        selected = self._entry.options.get("plate_monitoring")
        return (
            isinstance(selected, dict)
            and self._policy.approved(selected.get(self._cam.identity))
            and plate_profiles.fixed_view(self._cam)
        )

    @callback
    def _sync(self):
        if self._removed or not self._policy:
            return
        if not self._allowed():
            self._pause()
            if self._worker and not self._worker.cancelling():
                self._stopping_for_controls = True
                self._worker.cancel()
            return
        if self._worker is None:
            self._worker = self._entry.async_create_background_task(
                self.hass, self._monitor(), "ELMA vehicle arrivals"
            )
            self._worker.add_done_callback(self._finished)

    @callback
    def _finished(self, task):
        if task is not self._worker:
            return
        self._worker = None
        if not self._removed:
            self._pause()
            if self._stopping_for_controls:
                self._stopping_for_controls = False
                self._sync()

    @callback
    def _pause(self):
        self._policy.reset()
        if self._attr_available:
            self._attr_available = False
            self.async_write_ha_state()

    @callback
    def _result(self, now, stable, observation):
        if not stable:
            self._pause()
            return
        if not self._attr_available:
            self._attr_available = True
            self.async_write_ha_state()
        result = self._policy.observe(now, observation)
        if result:
            self._trigger_event(*result)
            self.async_write_ha_state()

    async def _monitor(self):
        try:
            if self._removed or not self._allowed():
                return
            async with self._cam.hub.subscribe(monitor=True) as frames:
                await self._read(frames)
        except Exception:  # noqa: BLE001 - never emit decoder or calibration data
            # Stop on unexpected faults. The hub itself handles reconnects.
            return

    async def _read(self, frames):
        hub = self._cam.hub
        decoder = VideoDecoder()
        source = last_stamp = offset = last_sample = None
        due = 0.0
        while not self._removed:
            try:
                async with asyncio.timeout(1.2):
                    arrived, frame = await anext(frames)
            except TimeoutError:
                self._pause()
                if not self._allowed():
                    return
                continue
            except StopAsyncIteration:
                return
            if not self._allowed():
                self._pause()
                return
            if last_sample is not None and arrived - last_sample > 0.8:
                self._pause()
                last_sample = None
            current = (frames.generation, hub.control_epoch)
            stamp = frame.timestamp_ms
            if source is None or source[0] != current[0]:
                offset = None
            if (
                current != source
                or not stamp
                or (last_stamp is not None and not 0 < stamp - last_stamp <= 800)
            ):
                self._pause()
                source = current
                due = 0.0
                decoder = VideoDecoder()
            last_stamp = stamp
            if not stamp or hub.control_epoch % 2:
                continue
            delay = arrived - stamp / 1000
            offset = delay if offset is None else min(delay, offset)
            if delay - offset > _MAX_AGE or time.monotonic() - arrived > _MAX_AGE:
                self._pause()
                decoder = VideoDecoder()
                continue
            sample = arrived >= due
            result = await self.hass.async_add_executor_job(
                _process, decoder, frame, source, self._policy.profile, sample
            )
            if self._removed:
                return
            if not self._allowed():
                self._pause()
                return
            if (
                source != (frames.generation, hub.control_epoch)
                or not hub.streaming
                or time.monotonic() - arrived > _MAX_AGE
            ):
                self._pause()
                continue
            if result is not None:
                last_sample = arrived
                due = arrived + _PERIOD
                self._result(arrived, *result)
