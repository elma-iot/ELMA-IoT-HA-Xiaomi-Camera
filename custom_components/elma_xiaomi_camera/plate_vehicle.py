"""Verify a registered vehicle across independent kinds of local evidence."""

from __future__ import annotations

import numpy as np

from . import plate_vision as vision
from . import vehicle_model
from .plate_text import EnrollmentIssue

_INVALID = "Vehicle evidence unavailable"


def _paint(rgb, box):
    # Sample left/right body panels and the bumper just below the plate.
    # Keep the plate itself outside all patches. These positions approximate
    # painted areas and can include trim or reflections at unusual angles.
    a, b, c, d = box
    w = c - a
    x, y = (a + c) / 2, (b + d) / 2
    patches = []
    for l, t, r, v in [
        (-1.25, -0.48, -0.68, -0.13),
        (0.68, -0.48, 1.25, -0.13),
        (-1.25, -0.12, -0.68, 0.20),
        (0.68, -0.12, 1.25, 0.20),
        (-0.70, 0.25, 0, 0.53),
        (0, 0.25, 0.70, 0.53),
    ]:
        crop = np.asarray(
            rgb.crop((x + w * l, y + w * t, x + w * r, y + w * v)), dtype=np.float32
        )
        patches.append(np.median(crop, axis=(0, 1)))
    return np.asarray(patches)


def _evidence(image, gray, reading):
    box, _, (shapes, _), widths, shade = reading
    a, b, c, d = box
    w = c - a
    x, y = (a + c) / 2, (b + d) / 2
    # Allow a little context to fall outside the image, but require the body.
    if (
        x < 1.55 * w
        or x + 1.55 * w > image.width
        or y < 1.5 * w
        or y + 0.60 * w > image.height
    ):
        raise ValueError(_INVALID)
    with (
        image.to_image() as rgb,
        rgb.crop((x - 2.15 * w, y - 2.5 * w, x + 2.15 * w, y + w)) as crop,
    ):
        # Infrared night mode loses paint information even if the text is sharp.
        thumb = np.asarray(crop.resize((64, 64)), dtype=np.int16)
        if np.percentile(np.ptp(thumb, axis=2), 90) < 9:
            raise EnrollmentIssue("color")
        paint = _paint(rgb, box)
        level = paint.mean(axis=1)
        if np.count_nonzero((level > 6) & (level < 245)) < 4 or (
            np.median(level) < 40 and np.percentile(np.ptp(paint, axis=1), 75) < 5
        ):
            raise EnrollmentIssue("color")
        # Keep every independent vehicle check. Report lost paint information
        # first when night mode has also obscured the bumper contours.
        body = vision._vehicle(gray, box, shade=shade)
        glyphs = vision._encode(shapes - 0.5, vision._GLYPH_DIM)
        pooled = vehicle_model.features(crop, retry_shadows=True)
    return {
        "version": 1,
        "shape": vision._descriptor(glyphs, widths, body),
        "appearance": pooled.tobytes().hex(),
        "paint": np.rint(paint).astype(np.uint8).tobytes().hex(),
    }


def _unpack(reference):
    if (
        type(reference) is not dict
        or set(reference) - {"spotlight"} != {"version", "shape", "appearance", "paint"}
        or ("spotlight" in reference and reference["spotlight"] is not True)
        or type(reference["version"]) is not int
        or reference["version"] != 1
    ):
        raise ValueError(_INVALID)

    def vector(key, length):
        item = reference[key]
        if type(item) is not str or len(item) != 2 * length:
            raise ValueError(_INVALID)
        return np.frombuffer(bytes.fromhex(item), dtype=np.uint8).reshape(length)

    pooled = vector("appearance", 512)
    paint = vector("paint", 18).reshape(6, 3)
    if not np.any(pooled) or not np.any(paint):
        raise ValueError(_INVALID)
    shape = reference["shape"]
    if (
        type(shape) is not dict
        or type(shape.get("w")) is not list
        or not 5 <= len(shape["w"]) <= 8
    ):
        raise ValueError(_INVALID)
    return (
        vision._decode(shape, count=len(shape["w"])),
        pooled,
        paint.astype(np.float32),
    )


def validate_reference(reference):
    """Bound and validate all private stored features on load."""
    _unpack(reference)


def _same_color(first, second):
    # Compare chroma separately from brightness. The floor limits noise gain
    # on dark finishes. A paint mismatch cannot be offset by a perfect OCR score.
    a, b = first.mean(axis=1), second.mean(axis=1)
    chroma_a = (first - a[:, None]) / (40 + a[:, None])
    chroma_b = (second - b[:, None]) / (40 + b[:, None])
    chroma = np.max(np.abs(chroma_a - chroma_b), axis=1)
    level = np.abs(a - b)
    return bool(
        np.median(chroma) <= 0.095
        and np.median(level) <= 26
        and np.count_nonzero((chroma <= 0.16) & (level <= 43)) >= 5
    )


def _matches(reference, candidate):
    (letters, widths, body), features, paint = _unpack(reference)
    (other, owidths, obody), ofeatures, opaint = _unpack(candidate)
    return bool(
        len(widths) == len(owidths)
        and _same_color(paint, opaint)
        and vision._cosine(features, ofeatures) >= 0.87
        and vision._cosine(body, obody) >= 0.86
        and vision._same_plate(vision._cosine(letters, other), widths - owidths)
    )


def enroll(image, region, plate):
    """One live color frame must show both the car and the entered plate."""
    gray = image.to_ndarray(format="gray")
    try:
        read, reading = vision.read_candidate(gray, region)
    except ValueError:
        raise EnrollmentIssue("plate") from None
    if not read:
        raise EnrollmentIssue("plate")
    if read != plate:
        raise EnrollmentIssue("mismatch")
    try:
        return _evidence(image, gray, reading)
    except EnrollmentIssue:
        raise
    except ValueError:
        raise EnrollmentIssue("car") from None


def identify(image, region, slots, references):
    """Read once per frame. Never fall back to an OCR-only match."""
    try:
        gray = image.to_ndarray(format="gray")
        read, reading = vision.read_candidate(gray, region)
        matches = [key for key, text in slots.items() if text == read]
        if not read or len(matches) != 1 or matches[0] not in references:
            return None
        alias = matches[0]
        candidate = _evidence(image, gray, reading)
        return alias if _matches(references[alias], candidate) else None
    except ValueError:
        return None
