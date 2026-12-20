"""Optional paired spotlight and ambient measurements on a stationary vehicle."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import numpy as np

from . import plate_light, vehicle_model
from . import plate_vehicle as vehicle
from . import plate_vision as vision
from .plate_geometry import rectify
from .plate_text import EnrollmentIssue

_INTERVAL = 0.34
_COOLDOWN = 60
_MAX_PAIR = 24


@dataclass(repr=False, slots=True)
class Sighting:
    """Transient geometry and projections only. No text, frames or image crops."""

    alias: str
    box: tuple
    quad: object
    dimensions: tuple
    letters: object
    widths: object
    appearance: object
    level: float


def _ambient(image, gray, reading, alias):
    box, quad, (shapes, _), widths, _ = reading
    a, b, c, d = box
    x, y, w = (a + c) / 2, (b + d) / 2, c - a
    if (
        x < 1.55 * w
        or x + 1.55 * w > image.width
        or y < 1.5 * w
        or y + 0.6 * w > image.height
    ):
        raise EnrollmentIssue("car")
    with image.to_image() as rgb:
        level = float(np.median(vehicle._paint(rgb, box).mean(axis=1)))
        # Dim bodywork can lose all chroma while the plate remains readable.
        # Never use the light to rescue a daytime mismatch or an unclassified object.
        if level >= 52 and np.percentile(rectify(gray, quad, 64, 14), 85) >= 145:
            return None
        # Include the silhouette and tires. The reflective text dominates a
        # tight nighttime crop and is a poor indicator of the object class.
        for half, top, bottom in ((2.6, 3.6, 1.6), (2.6, 3.3, 1.3)):
            try:
                bounds = x - half * w, y - top * w, x + half * w, y + bottom * w
                with rgb.crop(bounds) as crop, crop.resize((160, 160)) as thumb:
                    # Estimate the black level on the silhouette. Adjust only
                    # the classifier input, never the paint or OCR samples.
                    pedestal = min(32, float(np.percentile(np.asarray(thumb), 3)))
                    with thumb.point(
                        lambda v, low=pedestal: (v - low) * 1.35
                    ) as exposed:
                        appearance = vehicle_model.features(exposed)
                break
            except ValueError:
                continue
        else:
            raise EnrollmentIssue("car")
    return Sighting(
        alias,
        box,
        quad,
        gray.shape,
        vision._encode(shapes - 0.5, vision._GLYPH_DIM),
        widths,
        appearance,
        level,
    )


def _same(first, other):
    if (
        not isinstance(other, Sighting)
        or other.alias != first.alias
        or other.dimensions != first.dimensions
        or len(other.widths) != len(first.widths)
    ):
        return False
    width = first.box[2] - first.box[0]
    return bool(
        np.max(np.abs(first.quad - other.quad)) <= max(3, width * 0.055)
        and vision._same_plate(
            vision._cosine(first.letters, other.letters), first.widths - other.widths
        )
        and vision._cosine(first.appearance, other.appearance) >= 0.82
    )


def _lit(image, first):
    gray = image.to_ndarray(format="gray")
    if gray.shape != first.dimensions:
        raise EnrollmentIssue("movement")
    # Verify that the reflective rectangle still occupies the original location,
    # including dark borders outside its four edges. Its letters may be blown out.
    center = first.quad.mean(axis=0)
    probe = rectify(gray, center + (first.quad - center) * 1.5, 96, 30)
    inside = probe[6:24, 18:78]
    border = np.concatenate(
        [
            probe[:3, :].ravel(),
            probe[-3:, :].ravel(),
            probe[:, :8].ravel(),
            probe[:, -8:].ravel(),
        ]
    )
    if np.median(inside) < 135 or np.percentile(inside, 50) - np.median(border) < 55:
        raise EnrollmentIssue("movement")
    for part in (inside[:, :15], inside[:, -15:], inside[:5, :], inside[-5:, :]):
        if np.median(part) < 115:
            raise EnrollmentIssue("movement")
    with image.to_image() as rgb:
        paint = vehicle._paint(rgb, first.box)
        level = paint.mean(axis=1)
        if (
            np.count_nonzero((level > 6) & (level < 245)) < 4
            or np.median(level) < first.level + 8
            or np.percentile(np.ptp(paint, axis=1), 75) < 5
        ):
            raise EnrollmentIssue("color")
    try:
        body = vision._vehicle(gray, first.box)
    except ValueError:
        raise EnrollmentIssue("car") from None
    return {
        "version": 1,
        "spotlight": True,
        "shape": vision._descriptor(first.letters, first.widths, body),
        "appearance": first.appearance.tobytes().hex(),
        "paint": np.rint(paint).astype(np.uint8).tobytes().hex(),
    }


def _read(image, region, expected, alias, *, enrolling=False):
    gray = image.to_ndarray(format="gray")
    try:
        text, reading = vision.read_candidate(gray, region)
    except ValueError:
        raise EnrollmentIssue("plate") from None
    if not text:
        raise EnrollmentIssue("plate")
    if text != expected:
        raise EnrollmentIssue("mismatch")
    if enrolling:
        try:
            return {**vehicle._evidence(image, gray, reading), "spotlight": True}
        except ValueError:
            pass
    candidate = _ambient(image, gray, reading, alias)
    if candidate is None:
        raise EnrollmentIssue("car")
    return candidate


def detect(image, region, slots, references):
    """Run in an executor. A Sighting requests verification and never means detected."""
    gray = image.to_ndarray(format="gray")
    try:
        text, reading = vision.read_candidate(gray, region)
        aliases = [a for a, value in slots.items() if value == text]
        if not text or len(aliases) != 1 or aliases[0] not in references:
            return None
        alias = aliases[0]
        reference = references[alias]
        try:
            regular = vehicle._evidence(image, gray, reading)
        except ValueError:
            regular = None
        if regular is not None:
            return alias if vehicle._matches(reference, regular) else None
        if reference.get("spotlight") is not True:
            return None
        candidate = _ambient(image, gray, reading, alias)
        if candidate is None:
            return None
        (letters, widths, _), features, _ = vehicle._unpack(reference)
        if (
            len(widths) == len(candidate.widths)
            and vision._same_plate(
                vision._cosine(letters, candidate.letters), widths - candidate.widths
            )
            and vision._cosine(features, candidate.appearance) >= 0.82
        ):
            return candidate
    except ValueError:
        pass
    return None


async def _sample(reader, region, process):
    def protected(image, box):
        try:
            return process(image, box)
        except EnrollmentIssue as exc:
            return exc.reason
        except ValueError:
            return "movement"

    return await reader.next_sample(region, protected, _INTERVAL, background=True)


async def _cycle(cam, reader, region, text, first, source, authorize, reference=None):
    started = time.monotonic()

    def valid():
        return (
            time.monotonic() - started < _MAX_PAIR
            and reader.valid_source(source)
            and authorize() is True
        )

    if not valid():
        raise EnrollmentIssue("movement")
    controls = cam.controls
    if started < controls.next_vehicle_light:
        raise EnrollmentIssue("cooldown")
    controls.next_vehicle_light = started + _COOLDOWN
    try:
        async with plate_light.temporary(cam, valid) as at:
            await asyncio.sleep(0.45)
            last_failure = "color"
            for _ in range(4):
                if not valid():
                    raise EnrollmentIssue("movement")
                arrived, current, lit_stamp, colored = await _sample(
                    reader, region, lambda img, _: _lit(img, first)
                )
                if current != source or not lit_stamp:
                    raise EnrollmentIssue("movement")
                if arrived < at + 0.25 or time.monotonic() - arrived > 1.5:
                    continue
                if isinstance(colored, dict):
                    break
                last_failure = colored
            else:
                raise EnrollmentIssue(last_failure)
    except plate_light.RestoreError:
        raise EnrollmentIssue("restore") from None
    except plate_light.LightError:
        raise EnrollmentIssue("lighting") from None
    # A successful on request alone is not evidence. Only use the color check
    # after the original state is verified, with two fresh ambient reads.
    if reference is not None and not vehicle._matches(reference, colored):
        raise EnrollmentIssue("car")
    off = time.monotonic()
    await asyncio.sleep(0.65)
    prior = None

    def after(image, box):
        result = _read(image, box, text, first.alias)
        if not _same(first, result):
            raise EnrollmentIssue("movement")
        return result

    # Automatic exposure may need several seconds to settle after glare.
    # Bound both capture time and work, including a stalled subscription.
    for _ in range(36):
        left = min(off + 13, started + _MAX_PAIR) - time.monotonic()
        if left <= 0 or not valid():
            raise EnrollmentIssue("movement")
        try:
            async with asyncio.timeout(left):
                arrived, current, stamp, last = await _sample(reader, region, after)
        except TimeoutError:
            raise EnrollmentIssue("movement") from None
        if current != source or not stamp or stamp <= lit_stamp or not valid():
            raise EnrollmentIssue("movement")
        if (
            arrived < off + 0.4
            or time.monotonic() - arrived > 1.5
            or not isinstance(last, Sighting)
        ):
            prior = None
            continue
        if (
            prior
            and 0.25 <= arrived - prior[0] <= 1.2
            and 250 <= stamp - prior[1] <= 1300
        ):
            return (arrived, source, stamp, first.alias), colored, last
        prior = arrived, stamp
    raise EnrollmentIssue("movement")


async def async_enroll(cam, preview, region, text, authorized, *, alias):
    """Enrollment can use a normal well-lit image without a hardware change."""

    def sample(image, area):
        return _read(image, area, text, alias, enrolling=True)

    try:
        prior = None
        reason = "plate"
        async with asyncio.timeout(12):
            for _ in range(8):
                if authorized() is not True:
                    raise EnrollmentIssue("movement")
                arrived, source, stamp, result = await _sample(preview, region, sample)
                if isinstance(result, dict):
                    return result, None
                if not isinstance(result, Sighting):
                    reason = result
                    continue
                if (
                    prior
                    and prior[1] == source
                    and stamp
                    and prior[2]
                    and stamp - prior[2] >= 250
                    and 0.25 <= arrived - prior[0] < 2
                    and _same(prior[3], result)
                ):
                    break
                prior = arrived, source, stamp, result
            else:
                raise EnrollmentIssue("movement" if prior else reason)
        async with asyncio.timeout(_MAX_PAIR):
            _, reference, last = await _cycle(
                cam, preview, region, text, result, source, authorized
            )
        if not authorized():
            raise EnrollmentIssue("movement")
        return reference, last
    except TimeoutError:
        raise EnrollmentIssue("movement") from None
    finally:
        preview.idle_after_sample()


async def async_verify(cam, reader, region, slot_alias, sighting, source, authorize):
    """Background uses only the opted-in reference of this physical camera."""
    plates = cam.plates
    reference = plates.references.get(slot_alias)
    if (
        not reference
        or reference.get("spotlight") is not True
        or slot_alias != sighting.alias
        or not authorize()
        or slot_alias not in plates.slots
    ):
        return None
    try:
        outcome, _, _ = await _cycle(
            cam,
            reader,
            region,
            plates.slots[slot_alias],
            sighting,
            source,
            authorize,
            reference,
        )
        return outcome
    except EnrollmentIssue:
        return None
