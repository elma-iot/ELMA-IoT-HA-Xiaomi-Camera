"""Opt-in, local plate presence for one fixed camera. Publish only slot names."""

from __future__ import annotations

import asyncio
import time
from contextvars import Context

from homeassistant.core import callback

from .plate_profiles import fixed_view

_PERIOD = 0.55
_FRESH = 1.5
_CLEAR = 4.0
_RETRY = 3.0
_FAULT = object()


class Presence:
    """A single silent reader and OCR pass for all registered slots on this camera."""

    def __init__(self, hass, entry, cam):
        self._hass, self._entry, self._cam = hass, entry, cam
        self._worker = self._timer = self._unsubscribe = None
        self._closed = self._restart = False
        self._revision = 0
        self._changed_at = 0.0
        self._listeners = set()
        self._seen = {}
        self._pending = None
        self.available = False
        self.detected: set[str] = set()

    @callback
    def async_add_listener(self, listener):
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _publish(self, available, *, force=False):
        detected = set(self._seen)
        if force or self.available != available or detected != self.detected:
            self.available, self.detected = available, detected
            for listener in tuple(self._listeners):
                listener()

    def _pause(self, *, force=False):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._pending = None
        self._seen.clear()
        self._publish(False, force=force)

    def _allowed(self):
        return (
            not self._closed
            and self._cam.hub is not None
            and self._cam.plates.active
            and bool(self._cam.plates.slots)
            and fixed_view(self._cam)
        )

    @callback
    def changed(self):
        """Discard evidence from older registrations, including executor results."""
        if self._closed:
            return
        enabled = self._cam.plates.active and self._cam.plates.slots
        if not enabled and self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        if enabled and self._unsubscribe is None and self._cam.controls is not None:
            self._unsubscribe = self._cam.controls.async_add_listener(self._sync)
        self._revision += 1
        self._changed_at = time.monotonic()
        self._pause(force=True)
        self._sync()

    @callback
    def _sync(self):
        if not self._allowed():
            self._restart = False
            self._pause()
            if self._worker and not self._worker.cancelling():
                self._worker.cancel()
        elif self._worker and self._worker.cancelling():
            self._restart = True
        elif not self._worker:
            # A registration HTTP request must never become the reader's context.
            self._worker = Context().run(
                self._entry.async_create_background_task,
                self._hass,
                self._monitor(),
                "ELMA vehicle detection",
                eager_start=False,
            )
            self._worker.add_done_callback(self._finished, context=Context())

    def _finished(self, task):
        if task is self._worker:
            self._worker = None
            self._pause()
            if not self._closed and self._restart:
                self._restart = False
                self._sync()

    async def async_close(self):
        self._closed = True
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        self._listeners.clear()
        self._pause()
        if self._worker:
            if not self._worker.cancelling():
                self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)

    def _observe(self, arrived, slot):
        """Require two distinct matching samples. Only fresh video can clear a hit."""
        if self._timer:
            self._timer.cancel()
        self._timer = asyncio.get_running_loop().call_later(_FRESH, self._pause)
        for name, seen in list(self._seen.items()):
            if arrived - seen >= _CLEAR:
                del self._seen[name]
        prior = self._pending
        self._pending = (slot, arrived) if slot else None
        if slot and (
            slot in self._seen
            or (prior and prior[0] == slot and 0.3 <= arrived - prior[1] <= 1.1)
        ):
            self._seen[slot] = arrived
        # Avoid an intermediate Clear on reconnect while confirming a positive.
        self._publish(self.available or not slot or bool(self._seen))

    async def _monitor(self):
        from .plate_photo import LivePreview

        while self._allowed():
            reader = LivePreview(self._hass, self._cam)
            try:
                await self._read(reader)
            except Exception:  # noqa: BLE001 - never log OCR, decoder or packet data
                self._pause()
            finally:
                reader.close()
                await reader.wait_closed()
            if self._allowed():
                await asyncio.sleep(_RETRY)

    async def _read(self, reader):
        source = last_stamp = offset = last_sample = None
        while self._allowed():
            revision = self._revision
            arrived, current, stamp, slot = await self._identify(reader)
            if not self._allowed() or asyncio.current_task().cancelling():
                return
            if revision != self._revision or arrived < self._changed_at:
                continue
            if slot is _FAULT:
                self._pause()
                await asyncio.sleep(_RETRY)
                continue
            if source != current:
                self._pause()
                source, last_stamp, offset = current, None, None
            if not stamp or (last_stamp is not None and stamp - last_stamp < 250):
                self._pause()
                continue
            last_stamp = stamp
            delay = arrived - stamp / 1000
            offset = delay if offset is None else min(delay, offset)
            if time.monotonic() - arrived > _FRESH or delay - offset > _FRESH:
                self._pause()
                continue
            if last_sample is not None and arrived - last_sample > _FRESH:
                self._pause()
            last_sample = arrived
            self._observe(arrived, slot if slot in self._cam.plates.slots else None)

    async def _identify(self, reader):
        """Snapshot one registration revision. Never submit number strings as job names."""
        plates = self._cam.plates
        slots, references = dict(plates.slots), dict(plates.references)

        def recognize(image, region):
            try:
                from .plate_vehicle import identify

                return identify(image, region, slots, references)
            except Exception:  # noqa: BLE001 - a detector fault is not evidence of absence
                return _FAULT

        return await reader.next_sample(
            list(plates.region), recognize, _PERIOD, background=True
        )
