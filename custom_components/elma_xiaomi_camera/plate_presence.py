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
_NO_MATCH = object()
_REARM = 30.0
_ENROLLMENT = 8.0
_PENDING = 24.0


def _close_box(first, second):
    """Require substantial overlap with the original verified plate, without drift."""
    x, y, r, b = first
    u, v, s, t = second
    overlap = max(0, min(r, s) - max(x, u)) * max(0, min(b, t) - max(y, v))
    return overlap > 0 and overlap >= 0.55 * max((r - x) * (b - y), (s - u) * (t - v))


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
        self._candidate = self._enrollment = None
        self._boxes = {}
        self._inhibited = {}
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

    def _pause(self, *, force=False, starting=False):
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._pending = None
        self._candidate = None
        if not starting:
            self._enrollment = None
        self._boxes.clear()
        # An outage must never count towards an absence or re-arm the light.
        self._inhibited = dict.fromkeys(self._inhibited)
        self._seen.clear()
        self._publish(False, force=force)

    @callback
    def inhibit_light(self, alias, sighting=None):
        """Arm again only after continuous observed absence, even across reconnects."""
        self._inhibited[alias] = None
        if sighting is not None and sighting.alias == alias and self._eligible(alias):
            hub = self._cam.hub
            self._enrollment = (
                alias,
                tuple(sighting.box),
                time.monotonic(),
                hub.generation,
                hub.control_epoch,
            )

    def _absence(self, arrived, alias):
        for slot, since in list(self._inhibited.items()):
            if slot == alias:
                self._inhibited[slot] = None
            elif since is None:
                self._inhibited[slot] = arrived
            elif arrived - since >= _REARM:
                del self._inhibited[slot]

    def _eligible(self, alias):
        plates = self._cam.plates
        return (
            alias in plates.slots
            and plates.references.get(alias, {}).get("spotlight") is True
        )

    def _allowed(self):
        return (
            not self._closed
            and self._cam.hub is not None
            and self._cam.plates.active
            and bool(self._cam.plates.slots)
            and not getattr(self._cam.controls, "light_uncertain", False)
            and not getattr(self._cam.controls, "light_shutdown", False)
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
            if (
                self._worker
                and self._worker is not asyncio.current_task()
                and not self._worker.cancelling()
            ):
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

    def _observe(self, arrived, slot, *, verified=False, pending=False):
        """Require two distinct matching samples. Only fresh video can clear a hit."""
        if self._timer:
            self._timer.cancel()
        for name, seen in list(self._seen.items()):
            if arrived - seen >= _CLEAR:
                del self._seen[name]
                self._boxes.pop(name, None)
        self._timer = asyncio.get_running_loop().call_later(_FRESH, self._pause)
        prior = self._pending
        self._pending = (slot, arrived) if slot else None
        if slot and (
            verified
            or slot in self._seen
            or (prior and prior[0] == slot and 0.3 <= arrived - prior[1] <= 1.1)
        ):
            self._seen[slot] = arrived
        # Avoid an intermediate Clear on reconnect while confirming a positive.
        self._publish(self.available or (not slot and not pending) or bool(self._seen))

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
                self._pause(starting=source is None)
                source, last_stamp, offset = current, None, None
            if not stamp or (last_stamp is not None and stamp - last_stamp < 250):
                self._pause()
                continue
            last_stamp = stamp
            delay = arrived - stamp / 1000
            offset = delay if offset is None else min(delay, offset)
            if not 0 <= time.monotonic() - arrived <= _FRESH or delay - offset > _FRESH:
                self._pause()
                continue
            if last_sample is not None and arrived - last_sample > _FRESH:
                self._pause()
            last_sample = arrived
            if slot is None or type(slot) is str:
                self._candidate = None
                alias = slot if slot in self._cam.plates.slots else None
                self._absence(arrived, alias)
                self._observe(arrived, alias)
                continue

            from .plate_dual import Sighting

            if (
                not isinstance(slot, Sighting)
                or not self._eligible(slot.alias)
                or not reader.valid_source(source)
            ):
                self._pause()
                continue
            self._absence(arrived, slot.alias)
            result = await self._dim(reader, revision, source, arrived, slot)
            if result is None:
                continue
            if result is _NO_MATCH:
                # A completed check consumed its own frames. Avoid treating
                # that interval as a second, invented stream outage.
                last_sample = None
                continue
            after, new_source, new_stamp, alias = result
            if (
                new_source != source
                or alias != slot.alias
                or not new_stamp
                or new_stamp - stamp < 250
                or after - arrived < 0.3
                or not 0 <= time.monotonic() - after <= _FRESH
                or after - new_stamp / 1000 - offset > _FRESH
            ):
                self._pause()
                continue
            last_sample, last_stamp = after, new_stamp
            self._boxes[alias] = tuple(slot.box)
            self._observe(after, alias, verified=True)

    async def _dim(self, reader, revision, source, arrived, sighting):
        """A shadow reading can continue a verified track, never start one alone."""
        from .plate_dual import async_verify

        hub = self._cam.hub
        alias = sighting.alias
        prior, self._candidate = self._candidate, None
        if self._enrollment:
            saved, box, when, generation, epoch = self._enrollment
            self._enrollment = None
            if (
                saved == alias
                and 0 <= arrived - when <= _ENROLLMENT
                and source[0] == generation
                and epoch == hub.control_epoch
                and _close_box(box, sighting.box)
            ):
                self._boxes[alias] = box
                self._observe(arrived, alias, verified=True)
                return None
        if alias in self._boxes:
            if arrived - self._seen[alias] < _CLEAR and _close_box(
                self._boxes[alias], sighting.box
            ):
                self._observe(arrived, alias)
                return None
            self._boxes.pop(alias)
        if (
            alias in self._inhibited
            or time.monotonic() < getattr(self._cam.controls, "next_vehicle_light", 0)
            or getattr(self._cam.controls, "light_owner", None) is not None
        ):
            self._observe(arrived, None)
            return None
        if not (
            prior
            and prior[0] == alias
            and 0.3 <= arrived - prior[2] <= 1.1
            and _close_box(prior[1], sighting.box)
        ):
            self._candidate = (alias, tuple(sighting.box), arrived)
            self._observe(arrived, None, pending=True)
            return None

        def authorize():
            return (
                self._allowed()
                and self._eligible(alias)
                and revision == self._revision
                and self._cam.hub is hub
                and reader.valid_source(source)
            )

        if not authorize():
            self._pause()
            return None
        # During the bounded pair acquisition there is no reliable evidence
        # of absence. Do not accumulate time toward another flash.
        self._inhibited = dict.fromkeys(self._inhibited)
        self.inhibit_light(alias)
        self._observe(arrived, None, pending=True)
        if not self._seen:
            # Keep a prior clear state stable during a bounded check. A positive
            # state must still expire on the ordinary freshness deadline.
            self._timer.cancel()
            self._timer = None
        try:
            async with asyncio.timeout(_PENDING):
                result = await async_verify(
                    self._cam,
                    reader,
                    list(self._cam.plates.region),
                    alias,
                    sighting,
                    source,
                    authorize,
                )
        except TimeoutError:
            if revision == self._revision:
                self._pause()
            return None
        if revision != self._revision:
            return None
        if not authorize() or asyncio.current_task().cancelling():
            self._pause()
            return None
        if result is None:
            if not self._timer:
                self._timer = asyncio.get_running_loop().call_later(_FRESH, self._pause)
            return _NO_MATCH
        return result

    async def _identify(self, reader):
        """Snapshot one registration revision. Never submit number strings as job names."""
        plates = self._cam.plates
        slots, references = dict(plates.slots), dict(plates.references)

        def recognize(image, region):
            try:
                if any(ref.get("spotlight") is True for ref in references.values()):
                    from .plate_dual import detect

                    return detect(image, region, slots, references)
                from .plate_vehicle import identify

                return identify(image, region, slots, references)
            except Exception:  # noqa: BLE001 - a detector fault is not evidence of absence
                return _FAULT

        return await reader.next_sample(
            list(plates.region), recognize, _PERIOD, background=True
        )
