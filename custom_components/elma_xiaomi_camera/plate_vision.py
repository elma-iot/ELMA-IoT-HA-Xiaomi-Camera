"""Local plate detection and private vehicle template matching.

A worker receives a monochrome frame. Only quantized feature projections leave
enrollment. Treat those descriptors as sensitive vehicle identifiers.
The detector fits a bounded bright quadrilateral and corrects moderate tilt.
It rejects ambiguous matches and never attempts unconstrained OCR.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from math import ceil, floor, isfinite

import numpy as np

from .plate_geometry import quadrilaterals, rectify, refit

_MIN_WIDTH = 96
_MAX_WIDTH = 768
_COMPACT_WIDTH = 68
_COMPACT_HEIGHT = 12
_MIN_BRIGHT = 144
_SHADE_FLOOR = 96
_MIN_CONTRAST = 78
# Only the character reader can use this range. It requires fitted borders
# and independently measures contrast inside the plate before resampling.
_READ_FLOOR = 76
_READ_CONTRAST = 42
_GLYPH_DIM = 80
_BODY_DIM = 192
_VERSION = 1
_LIMIT = 16
_ALIASES = frozenset(f"vehicle_{i}" for i in range(1, _LIMIT + 1))
_INVALID = "Invalid plate descriptor"
_ENROLL = (
    "Use a bright, tightly marked seven-character plate with visible vehicle detail"
)
_HINTS = {
    "invalid": "Mark one car or its full plate inside the photo.",
    "compact": "Use a closer view. Include the whole bright plate, ideally at least 96 × 20 px.",
    "ambiguous": "More than one possible plate. Narrow the selection to a single vehicle.",
    "small": "The bright plate itself needs at least 96 × 20 px. Use a closer, sharper photo.",
    "interior": "The area inside the dark frame needs at least 96 × 20 px. Use a closer photo.",
    "large": "Draw around the plate alone. If the plate is wider than 768 px, use a wider shot.",
    "dark": "The plate region is too dark to verify. Try a clearer view with even lighting.",
    "uncertain": "No plate could be verified among several shapes. Select one vehicle or use a closer photo.",
    "contrast": "Too little contrast between light and dark areas. Use a sharper photo without glare.",
    "edges": "Could not locate both long edges of the plate. Include the whole plate in the search area or use a clearer photo.",
    "loose": "The plate does not fill the box. Draw tightly around the bright plate, leaving the bumper outside the box.",
    "crowded": "Too many possible plate edges. Narrow the search area to one vehicle.",
    "characters": "Could not separate seven characters in one row. Use a sharper, straight-on view with all characters visible.",
    "margin": "The plate is too close to the photo edge. Use a wider photo with space around the bumper and lights.",
    "body": "Too little detail around the plate. Use an evenly lit photo showing the bumper, grille or lights.",
    "similar": "The two vehicle views look too similar. Use one front photo and one rear photo showing the surrounding bodywork.",
    "different": "The front and rear plate patterns do not match. Check the vehicle and retake the less clear view.",
    "duplicate": "This plate pattern also matches another vehicle slot. Check for a duplicate or use clearer references.",
}


class ReferenceIssue(ValueError):
    """Panel-safe hints contain only fixed wording and source-pixel dimensions."""

    def __init__(self, reason, size=None):
        self.reason, self.size = reason, size
        self.hint = _HINTS[reason]
        if size is not None and all(type(v) is int and 0 <= v <= 4096 for v in size):
            width, height = size
            label = "Plate interior" if reason == "interior" else "Selection"
            self.hint = f"{label} is {width} × {height} px. {self.hint}"
        super().__init__(self.hint)


def _rect(gray, box):
    if (
        not isinstance(gray, np.ndarray)
        or gray.ndim != 2
        or gray.dtype != np.uint8
        or not 1 <= gray.shape[0] <= 2304
        or not 1 <= gray.shape[1] <= 4096
        or not isinstance(box, (list, tuple))
        or len(box) != 4
        or not all(type(v) in (int, float) and 0 <= v <= 1 and isfinite(v) for v in box)
    ):
        raise ValueError(_ENROLL)
    h, w = gray.shape
    x1, y1, x2, y2 = box
    if x2 <= x1 or y2 <= y1:
        raise ValueError(_ENROLL)
    return floor(x1 * w), floor(y1 * h), ceil(x2 * w), ceil(y2 * h)


def _runs(mask):
    # False padding ensures complete start/stop pairs on each row.
    padded = np.pad(mask, ((0, 0), (1, 1)))
    changes = padded[:, :-1] != padded[:, 1:]
    if np.count_nonzero(changes) > 260_000:
        raise ValueError(_ENROLL)
    return np.flatnonzero(changes).reshape(-1, 2).T


def _candidates(gray, area, *, corners=False):
    """Try level and modestly sloped plates with bounded row realignment."""
    left, top, right, bottom = area
    roi = gray[top:bottom, left:right]
    if roi.shape[0] < 20 or roi.shape[1] < _MIN_WIDTH:
        return []
    # Preserve every row, including single-pixel borders on distant plates.
    boxes = []
    for slope in (0, 0.14, -0.14, 0.07, -0.07, 0.18, -0.18):
        # Include shear padding in the budget, even for wide, short regions.
        pixels = roi.size + ceil(roi.shape[1] ** 2 * abs(slope))
        step = max(1, ceil(pixels / (1_100_000 if not slope else 410_000)))
        sample = roi[:, ::step]
        shift = np.rint(
            (np.arange(sample.shape[1]) * step - roi.shape[1] / 2) * slope
        ).astype(int)
        pad = int(np.max(np.abs(shift)))
        if slope:
            indices = np.arange(-pad, len(sample) + pad)[:, None] + shift
            sample = np.take_along_axis(
                sample, indices.clip(0, len(sample) - 1), axis=0
            )
            sample[(indices < 0) | (indices >= len(roi))] = 0
        for x1, y1, x2, y2, threshold in _edges(sample, step, slope):
            if step > 1:
                # Restore true horizontal edges after subsampling the search.
                cols = np.arange(max(0, x1 - step), min(right - left, x2 + 1))
                rows = (
                    y1
                    + 2
                    - pad
                    + np.rint((cols - roi.shape[1] / 2) * slope).astype(int)
                )
                bright = cols[roi[rows.clip(0, len(roi) - 1), cols] >= threshold]
                if not len(bright):
                    continue
                x1, x2 = int(bright[0]), int(bright[-1]) + 1
            x2 = min(x2, right - left)
            if not _MIN_WIDTH <= x2 - x1 <= _MAX_WIDTH:
                continue
            delta = (
                np.rint((np.arange(x1, x2) - roi.shape[1] / 2) * slope).astype(int)
                - pad
            )
            low, high = y1 + int(delta.min()), y2 + int(delta.max())
            if low < 0 or high > len(roi):
                continue
            box = (left + x1, top + low, left + x2, top + high)
            if any(
                max(abs(a - b) for a, b in zip(row[0], box, strict=True)) <= 2
                for row in boxes
            ):
                continue
            plate = roi[np.arange(y1, y2)[:, None] + delta, np.arange(x1, x2)]
            if corners:
                start, end = int(delta[0]), int(delta[-1])
                quad = np.array(
                    [
                        (left + x1, top + y1 + start),
                        (left + x2, top + y1 + end),
                        (left + x2, top + y2 + end),
                        (left + x1, top + y2 + start),
                    ],
                    dtype=float,
                )
                boxes.append((box, plate, quad))
            else:
                boxes.append((box, plate))
            if len(boxes) > 16:
                raise ReferenceIssue("crowded")
    return boxes


def _edges(sample, step, slope):
    """Pair long white horizontal edges, bounding repetitive scenes."""
    for threshold in (178, 138) if slope else (178, 138, 214):
        white = sample >= threshold
        if threshold == 138:
            # A thin border, fasteners or compression can break an otherwise
            # continuous edge. Bridge short gaps only for candidate search.
            radius = max(1, 6 // step)
            counts = np.pad(white, ((0, 0), (radius + 1, radius))).cumsum(
                axis=1, dtype=np.int16
            )
            span = radius * 2 + 1
            white = counts[:, span:] - counts[:, :-span] > radius
        start, stop = _runs(white)
        lengths = (stop - start) * step
        index = np.flatnonzero((lengths >= _MIN_WIDTH) & (lengths <= _MAX_WIDTH))
        if index.size > 10_000:
            raise ReferenceIssue("crowded")
        y, x = np.divmod(start[index], white.shape[1] + 1)
        width = stop[index] - start[index]
        # Verify dark surroundings above and below, separate from the ink.
        points = x[:, None] + (width[:, None] * np.arange(1, 17)) // 17
        distance = 2 if slope else 1
        above = white[np.maximum(y - distance, 0)[:, None], points].sum(axis=1)
        below = white[np.minimum(y + distance, len(white) - 1)[:, None], points].sum(
            axis=1
        )
        heads = np.flatnonzero((above <= 6) | (y == 0))
        tails = np.flatnonzero((below <= 6) | (y == len(white) - 1))
        if len(heads) > 300 or len(tails) > 300:
            raise ReferenceIssue("crowded")
        if not len(heads) or not len(tails):
            continue
        h = y[tails] - y[heads, None] + 1
        w = width[heads, None] * step
        hit = (
            (h >= 20)
            & (3.5 * h <= w)
            & (w <= 6.2 * h)
            & (np.abs(x[heads, None] - x[tails]) * step <= w * 0.03)
            & (np.abs(width[heads, None] - width[tails]) * step <= w * 0.04)
        )
        if np.count_nonzero(hit) > 48:
            raise ReferenceIssue("crowded")
        for i, j in zip(*np.nonzero(hit), strict=True):
            a, b = heads[i], tails[j]
            x1 = int(x[a] + x[b]) * step // 2
            x2 = x1 + int(width[a] + width[b]) * step // 2
            yield x1, int(y[a]), x2, int(y[b]) + 1, threshold


@lru_cache(maxsize=2)
def _projection(dim, length):
    """Fixed signed projections mix pooled image features into compact vectors."""
    rng = np.random.default_rng(0x454C4D41 + dim)
    return (
        rng.integers(0, 2, (dim, length), dtype=np.uint8).astype(np.float32) * 2
    ) - 1


def _encode(features, dim):
    vectors = features.reshape(len(features), -1)
    projected = np.einsum("ij,kj->ik", vectors, _projection(dim, vectors.shape[1]))
    length = np.linalg.norm(projected, axis=1, keepdims=True)
    if np.any(length < 1e-4):
        raise ValueError(_ENROLL)
    return np.rint(projected * (120 / length)).astype(np.int8)


def _sample_glyph(ink):
    """Bilinear, size-normalized silhouette for a single dark glyph."""
    # Use ink moments to compensate for fractional edge pixels on small plates.
    h, w = ink.shape
    yweights, xweights = ink.sum(axis=1) / ink.sum(), ink.sum(axis=0) / ink.sum()
    yc, xc = np.arange(h) @ yweights, np.arange(w) @ xweights
    sy = np.sqrt(((np.arange(h) - yc) ** 2) @ yweights + 1 / 12)
    sx = np.sqrt(((np.arange(w) - xc) ** 2) @ xweights + 1 / 12)
    ink = np.pad(ink, 1)
    h, w = ink.shape
    y = np.clip((np.arange(18, dtype=np.float32) - 8.5) * sy / 4.5 + yc + 1, 0, h - 1)
    x = np.clip((np.arange(12, dtype=np.float32) - 5.5) * sx / 3 + xc + 1, 0, w - 1)
    i, j = y.astype(np.intp), x.astype(np.intp)
    dy, dx = (y - i)[:, None], x - j
    rows = (1 - dy) * ink[i] + dy * ink[np.minimum(i + 1, h - 1)]
    result = (1 - dx) * rows[:, j] + dx * rows[:, np.minimum(j + 1, w - 1)]
    return result.astype(np.float32)


def _rim(edge, threshold=126):
    """Thickness of a continuous dark frame, bounded by the plate margin."""
    margin = edge[: max(1, round(0.1 * min(edge.shape)))]
    return int(
        np.logical_and.accumulate((margin < threshold).mean(axis=1) > 0.75).sum()
    )


def _glyphs(plate, *, compact=False, source=None, shade=None, preview=False):
    # A marked rectangle may still include the dark outer border. Discard it
    # before measuring native resolution. Compact views require four fitted
    # edges and undergo the same seven-character and comparison checks.
    native_h, native_w = plate.shape
    rim = 126 if shade is None else sum(shade) / 2
    top, left = _rim(plate, rim), _rim(plate.T, rim)
    plate = plate[
        top : native_h - _rim(plate[::-1], rim),
        left : native_w - _rim(plate.T[::-1], rim),
    ]
    h, w = plate.shape
    if compact and (w < _COMPACT_WIDTH or h < _COMPACT_HEIGHT):
        raise ReferenceIssue("compact", (w, h))
    if not compact and (w < _MIN_WIDTH or h < 20):
        raise ReferenceIssue("interior", (w, h))
    dark, bright = np.percentile(plate, (4, 85))
    dim_read = preview and compact and shade is not None and source is not None
    floor = _READ_FLOOR if dim_read else _SHADE_FLOOR
    if bright < (_MIN_BRIGHT if shade is None else floor):
        raise ReferenceIssue("dark")
    if bright - dark < (_READ_CONTRAST if dim_read else _MIN_CONTRAST):
        raise ReferenceIssue("contrast")
    fine_grid = source is not None and compact and native_w < 144
    if fine_grid:
        # After all native size and contrast checks, sample the original
        # quadrilateral at subpixel intervals. A single, slightly slanted
        # ink bridge can otherwise fuse adjacent characters on a small plate.
        fw, fh = round(1.5 * native_w), round(1.5 * native_h)
        fine = rectify(*source, fw, fh)
        plate = fine[
            round(top * fh / native_h) : round((top + h) * fh / native_h),
            round(left * fw / native_w) : round((left + w) * fw / native_w),
        ]
        h, w = plate.shape
    ink = np.clip(
        (float(bright) - plate.astype(np.float32)) / float(bright - dark), 0, 1
    )
    # Ignore faint interpolation fringes when separating compact characters.
    mask = ink >= (0.55 if fine_grid else 0.5)
    if not 0.07 <= mask.mean() <= 0.49:
        raise ValueError(_ENROLL)
    # Columns separate glyphs. Ignore short hyphens and the country panel.
    inset = max(1, round(0.04 * h))
    # Keep only marks connected to a stroke in the main band of the text.
    # Screw heads and the frame must not become part of an adjacent glyph.
    mask[:inset] = mask[-inset:] = False
    for edge in (mask, mask[::-1]):
        for row in range(round(0.15 * h) - 1, inset - 1, -1):
            inner = edge[row + 1]
            supported = inner.copy()
            supported[1:] |= inner[:-1]
            supported[:-1] |= inner[1:]
            edge[row] &= supported
    starts, ends = _runs((mask.sum(axis=0) >= max(1, h * 0.02))[None, :])
    if len(starts) > 16:
        raise ValueError(_ENROLL)
    letters = []
    for a, b in zip(starts, ends, strict=True):
        if b - a < 0.075 * h:
            continue
        ys = np.flatnonzero(mask[:, a:b].any(axis=1))
        if len(ys) < h * 0.44:
            continue
        first, last = ys[0], ys[-1] + 1
        if a < 0.08 * w and (last - first > 0.92 * h or b - a > 0.68 * h):
            continue
        letters.append((a, b, first, last))

    def dash(index):
        start, end = letters[index][1], letters[index + 1][0]
        ys, xs = np.where(mask[:, start:end])
        return (
            len(xs) >= 2
            and np.ptp(xs) >= 1
            and np.ptp(ys) <= 0.27 * h
            and 0.26 * h < ys.mean() < 0.72 * h
        )

    if len(letters) == 8 and letters[0][1] < 0.15 * w:
        if not preview:
            letters.pop(0)
        else:
            # An emblem can look like a full character at low resolution.
            # Require independent negative-class evidence before dropping it.
            # Never strip an actual leading character to fit an entered number.
            from .plate_text import non_character

            a, b, first, last = letters[0]
            gap = letters[1][0] - b
            if (
                a < 0.055 * w
                and gap >= 0.035 * w
                and (gap > 0.06 * w or (dash(2) and dash(4)))
                and non_character(
                    _sample_glyph(ink[first:last, a:b]),
                    round(100 * (b - a) / (last - first)),
                )
            ):
                letters.pop(0)
    if not (5 <= len(letters) <= 8) or (not preview and len(letters) != 7):
        raise ValueError(_ENROLL)
    widths, heights, samples = [], [], []
    for a, b, first, last in letters:
        height = last - first
        if height < 0.45 * h or height > 0.94 * h or b - a > 1.08 * height:
            raise ValueError(_ENROLL)
        heights.append(height)
        widths.append(round(100 * (b - a) / height))
        samples.append(_sample_glyph(ink[first:last, a:b]))
    if min(heights) < max(heights) * 0.80 or letters[-1][1] - letters[0][0] < 0.60 * w:
        raise ValueError(_ENROLL)
    shapes = np.stack(samples)
    if preview:
        # Two visible separators give layout evidence independent of any
        # registered number. Other arrangements use unconstrained labels.
        return (shapes, bool(len(letters) == 7 and dash(1) and dash(3))), np.array(
            widths, dtype=np.int16
        )
    return _encode(shapes - 0.5, _GLYPH_DIM), np.array(widths, dtype=np.int16)


def _vehicle(gray, box, *, shade=None):
    """Compare grayscale bodywork contours outside a generous plate exclusion."""
    x1, y1, x2, y2 = box
    w = x2 - x1
    left, right = x1 - round(0.80 * w), x2 + round(0.80 * w)
    t, b = y1 - round(0.55 * w), y2 + round(0.30 * w)
    if left < 0 or t < 0 or right > gray.shape[1] or b > gray.shape[0]:
        raise ReferenceIssue("margin")
    view = gray[t:b, left:right]
    # Pool surrounding appearance to fixed cells. The middle band excludes
    # the complete plate and frame so a familiar plate alone cannot pass.
    rows = np.linspace(0, len(view), 22, dtype=int)
    cols = np.linspace(0, view.shape[1], 53, dtype=int)
    sums = np.add.reduceat(view, rows[:-1], axis=0, dtype=np.float32)
    pooled = np.add.reduceat(sums, cols[:-1], axis=1)
    pooled /= np.diff(rows)[:, None] * np.diff(cols)
    outside = np.ones_like(pooled, dtype=bool)
    outside[8:18, 14:38] = False
    values = pooled[outside]
    spread = values.std()
    if spread < 14:
        if shade is None:
            raise ReferenceIssue("body")
        # A reflective plate in shadow gives a local exposure reference. Bound
        # compensation and reject flat, noisy or isolated-highlight surrounds.
        gain = min(2.6, 210 / max(_MIN_CONTRAST, shade[1] - shade[0]))
        if spread * gain < 14 or np.ptp(np.percentile(values, (2, 98))) * gain < 42:
            raise ReferenceIssue("body")
        adjacent = np.concatenate(
            [
                np.diff(pooled, axis=0)[outside[:-1] & outside[1:]],
                np.diff(pooled, axis=1)[outside[:, :-1] & outside[:, 1:]],
            ]
        )
        if np.mean(adjacent**2) > 1.25 * spread**2:
            raise ReferenceIssue("body")
    pooled = np.clip((pooled - values.mean()) / spread, -2, 2)
    pooled[~outside] = 0
    horizontal = np.diff(pooled, axis=1)
    vertical = np.diff(pooled, axis=0)
    if np.mean(np.abs(horizontal)) + np.mean(np.abs(vertical)) < 0.10:
        raise ReferenceIssue("body")
    vector = np.concatenate((pooled[outside], horizontal.ravel(), vertical.ravel()))
    return _encode(vector[None, :], _BODY_DIM)[0]


def _decode(descriptor, *, count=7):
    if (
        not isinstance(descriptor, dict)
        or descriptor.keys() != {"v", "p", "w", "c"}
        or type(descriptor["v"]) is not int
        or descriptor["v"] != _VERSION
        or type(descriptor["p"]) is not str
        or len(descriptor["p"]) != 2 * count * _GLYPH_DIM
        or type(descriptor["c"]) is not str
        or len(descriptor["c"]) != 2 * _BODY_DIM
        or type(descriptor["w"]) is not list
        or len(descriptor["w"]) != count
        or not all(type(n) is int and 5 <= n <= 108 for n in descriptor["w"])
    ):
        raise ValueError(_INVALID)
    try:
        glyphs = np.frombuffer(bytes.fromhex(descriptor["p"]), np.int8).reshape(
            count, _GLYPH_DIM
        )
        body = np.frombuffer(bytes.fromhex(descriptor["c"]), np.int8).reshape(_BODY_DIM)
    except ValueError:
        raise ValueError(_INVALID) from None
    if not (
        np.all(np.abs(np.linalg.norm(glyphs, axis=1) - 120) < 4)
        and abs(np.linalg.norm(body) - 120) < 5
    ):
        raise ValueError(_INVALID)
    return glyphs, np.array(descriptor["w"], dtype=np.int16), body


def validate_descriptor(descriptor):
    """Raise ValueError on invalid persisted enrollment data."""
    _decode(descriptor)


def _descriptor(glyphs, widths, body):
    return {
        "v": _VERSION,
        "p": glyphs.tobytes().hex(),
        "w": widths.tolist(),
        "c": body.tobytes().hex(),
    }


def enroll(gray, box):
    """Fit a marked plate. Never include a pixel crop or text in the result."""
    area = _rect(gray, box)
    x1, y1, x2, y2 = area
    w, h = x2 - x1, y2 - y1
    if w < _MIN_WIDTH or h < 20:
        raise ReferenceIssue("small", (w, h))
    if w > _MAX_WIDTH * 1.1 or h > 390:
        raise ReferenceIssue("large", (w, h))
    candidates = _candidates(gray, area)
    if not candidates:
        # Explain lighting only when no subregion could pass the existing
        # brightness or contrast test. Never infer the cause from a missed edge.
        marked = gray[y1:y2, x1:x2]
        if marked.max() < _MIN_BRIGHT:
            raise ReferenceIssue("dark")
        if np.ptp(marked) < _MIN_CONTRAST:
            raise ReferenceIssue("contrast")
        raise ReferenceIssue("edges")
    # A later candidate can still succeed. Keep only a reason and dimensions,
    # never an exception traceback retaining an image or intermediate crop.
    failure = ("loose", None)
    for candidate, plate in candidates:
        if (
            candidate[2] - candidate[0] < 0.88 * w
            or candidate[3] - candidate[1] < 0.74 * h
        ):
            continue
        try:
            glyphs, widths = _glyphs(plate)
            body = _vehicle(gray, candidate)
        except ReferenceIssue as exc:
            if failure[0] == "loose" or exc.reason in ("margin", "body"):
                failure = (exc.reason, exc.size)
            continue
        except ValueError:
            if failure[0] == "loose":
                failure = ("characters", None)
            continue
        return _descriptor(glyphs, widths, body)
    raise ReferenceIssue(*failure)


def _automatic_candidates(gray, area, *, preview=False):
    """Use projective corners, retaining the previous shear for existing profiles."""
    for quad, crop in quadrilaterals(
        gray, area, _COMPACT_WIDTH, _MAX_WIDTH, _COMPACT_HEIGHT, low_light=preview
    ):
        box = tuple(map(round, (*quad.min(axis=0), *quad.max(axis=0))))
        yield box, quad, crop, True
    for box, crop, quad in _candidates(gray, area, corners=True):
        yield box, quad, crop, False


def _readings(gray, area, *, preview=False):
    """Group multiple projections of one plate. Never choose between vehicles."""
    left, top, right, bottom = area
    if right - left < _COMPACT_WIDTH or bottom - top < _COMPACT_HEIGHT:
        raise ReferenceIssue("compact", (right - left, bottom - top))
    marked = gray[top:bottom, left:right]
    floor = _READ_FLOOR if preview else _SHADE_FLOOR
    contrast = _READ_CONTRAST if preview else _MIN_CONTRAST
    if marked.max() < floor:
        raise ReferenceIssue("dark")
    if np.ptp(marked) < contrast:
        raise ReferenceIssue("contrast")
    found = []
    failures = set()
    for box, quad, crop, rectified in _automatic_candidates(
        gray, area, preview=preview
    ):
        # Only a fitted quadrilateral can use the low-light path. Verify
        # unmodified local contrast before adjusting the rim or body tests.
        shade = None
        if rectified:
            low, high = np.percentile(crop, (4, 85))
            if floor <= high < _MIN_BRIGHT and high - low >= contrast:
                shade = (low, high)
        try:
            glyphs, widths = _glyphs(
                crop,
                compact=rectified,
                source=(gray, quad),
                shade=shade,
                preview=preview,
            )
        except ReferenceIssue as exc:
            failures.add(exc.reason)
            continue
        except ValueError:
            failures.add("characters")
            continue
        if found:
            first = found[0][0]
            # A broken border can yield a shorter fragment nested in the
            # same plate. Only group boxes that share most of both axes.
            if any(
                min(first[i + 2], box[i + 2]) - max(first[i], box[i])
                < 0.70 * max(first[i + 2] - first[i], box[i + 2] - box[i])
                for i in (0, 1)
            ):
                raise ReferenceIssue("ambiguous")
        body = shade if preview else _vehicle(gray, box, shade=shade)
        found.append((box, quad, glyphs, widths, body))
    if not found:
        if len(failures) > 1:
            raise ReferenceIssue("uncertain")
        raise ReferenceIssue(next(iter(failures), "edges"))
    # A higher threshold can split off the last glyph. Use the most complete
    # projection for enrollment and never match a narrower fragment by itself.
    longest = max(row[0][2] - row[0][0] for row in found)
    return [row for row in found if row[0][2] - row[0][0] >= 0.95 * longest]


def _shade_vote(gray, reading):
    """Recheck compact dim plates at several local edge levels, independent of slots."""
    from .plate_text import classify

    _, q, _, _, (lo, hi) = reading
    votes = {}
    examples = {}
    for fraction in (0.15, 0.25, 0.32, 0.4, 0.5, 0.6, 0.65):
        result = refit(
            gray,
            q,
            float(lo + fraction * (hi - lo)),
            _COMPACT_WIDTH,
            _MAX_WIDTH,
            _COMPACT_HEIGHT,
        )
        if result is None:
            continue
        quad, crop = result
        shade = tuple(np.percentile(crop, (4, 85)))
        try:
            (shapes, separated), widths = _glyphs(
                crop, compact=True, source=(gray, quad), shade=shade, preview=True
            )
        except ValueError:
            continue
        text = classify(shapes, widths, separated, minimum=0.90)
        if text:
            votes[text] = votes.get(text, 0) + 1
            box = tuple(map(round, (*quad.min(axis=0), *quad.max(axis=0))))
            examples.setdefault(text, []).append(
                (box, quad, (shapes, separated), widths, shade)
            )
    if votes:
        best = max(votes, key=votes.get)
        if votes[best] >= 2 and votes[best] * 3 >= 2 * sum(votes.values()):
            # A single threshold near the edge of a reflective plate can
            # change glyph widths as exposure recovers. Pool only projections
            # that independently decoded the exact same text. The center fit
            # keeps a real, measured outline for the later position checks.
            fits = examples[best]
            box, quad, (_, separated), _, shade = fits[len(fits) // 2]
            shapes = np.mean([row[2][0] for row in fits], axis=0)
            widths = np.rint(np.median([row[3] for row in fits], axis=0)).astype(
                np.int16
            )
            return best, (box, quad, (shapes, separated), widths, shade)
    return None, reading


def read_candidate(gray, box):
    """Return one unambiguous text and its geometry. Never consult a whitelist."""
    from .plate_text import classify

    readings = _readings(gray, _rect(gray, box), preview=True)
    choices = {}
    for candidate in readings:
        if candidate[-1] is not None:
            # All returned projections refer to the same physical candidate.
            # Bound processing to one set of local refinements per plate.
            if candidate is not readings[0]:
                continue
            text, verified = _shade_vote(gray, candidate)
            if text:
                choices.setdefault(text, verified)
            continue
        (shapes, separated), widths = candidate[2:4]
        text = classify(shapes, widths, separated)
        if text:
            choices.setdefault(text, candidate)
    if len(choices) == 1:
        return next(iter(choices.items()))
    return None, readings[0]


def read_plate(gray, box):
    """The admin panel may show an outline even when OCR abstains."""
    try:
        text, (_, quad, *_) = read_candidate(gray, box)
    except ValueError:
        return None, None
    return text, (quad / gray.shape[::-1]).tolist()


def locate(gray, box):
    """Locate a single plate in a loose selection, returning features and corners."""
    try:
        area = _rect(gray, box)
    except ValueError:
        raise ReferenceIssue("invalid") from None
    try:
        _, quad, glyphs, widths, body = _readings(gray, area)[0]
    except ReferenceIssue:
        raise
    except ValueError:
        raise ReferenceIssue("crowded") from None
    h, w = gray.shape
    return _descriptor(glyphs, widths, body), (quad / (w, h)).tolist()


def _cosine(a, b):
    left, right = a.astype(np.float32), b.astype(np.float32)
    return np.sum(left * right, axis=-1) / (
        np.linalg.norm(left, axis=-1) * np.linalg.norm(right, axis=-1)
    )


def _same_plate(scores, width_delta):
    return (
        (np.min(scores, axis=-1) >= 0.93)
        & (np.mean(scores, axis=-1) >= 0.96)
        & (np.max(np.abs(width_delta), axis=-1) <= 12)
    )


def _references(references):
    if not isinstance(references, Mapping) or not 1 <= len(references) <= _LIMIT:
        raise ValueError(_INVALID)
    decoded = []
    owners = []
    for alias, sides in references.items():
        if (
            alias not in _ALIASES
            or not isinstance(sides, Mapping)
            or set(sides) not in ({"view"}, {"front", "rear"})
        ):
            raise ValueError(_INVALID)
        if "view" in sides:
            decoded.append(_decode(sides["view"]))
            owners.append(alias)
            continue
        front, rear = _decode(sides["front"]), _decode(sides["rear"])
        if _cosine(front[2], rear[2]) > 0.90:
            raise ReferenceIssue("similar")
        decoded.extend((front, rear))
        owners.extend((alias, alias))
    glyphs, widths, bodies = (np.stack(v) for v in zip(*decoded, strict=True))
    glyphs = glyphs.astype(np.float32)
    glyphs /= np.linalg.norm(glyphs, axis=-1, keepdims=True)
    # Each row may match exactly itself and the other view of that alias.
    scores = np.einsum("ijk,ljk->ilj", glyphs, glyphs)
    grouped = _same_plate(scores, widths[:, None] - widths[None, :])
    groups = np.array(owners)
    same_vehicle = groups[:, None] == groups[None, :]
    if not np.array_equal(grouped, same_vehicle):
        if np.any(grouped & ~same_vehicle):
            raise ReferenceIssue("duplicate")
        raise ReferenceIssue("different")
    return groups, glyphs, widths, bodies


def validate_references(references):
    """Reject inconsistent views and duplicate identities before monitoring."""
    _references(references)


def match(gray, region, references):
    """Return one unambiguous vehicle, view and normalized plate box or None."""
    try:
        area = _rect(gray, region)
        aliases, glyphs, widths, bodies = _references(references)
        result = None
        for box, _, plate, width, body in _readings(gray, area):
            recognised = _same_plate(_cosine(plate, glyphs), widths - width)
            matches = np.flatnonzero(recognised)
            if not len(matches):
                continue
            alias = str(aliases[matches[0]])
            if np.any(aliases[matches] != alias):
                return None
            rows = np.flatnonzero(aliases == alias)
            scores = _cosine(body, bodies[rows])
            if max(scores) < 0.88 or (
                len(rows) == 2 and abs(scores[0] - scores[1]) < 0.12
            ):
                return None
            index = int(np.argmax(scores))
            if not recognised[rows[index]]:
                return None
            side = "view" if len(rows) == 1 else ("front", "rear")[index]
            if result is None:
                result = (alias, side, box)
            elif (alias, side) != result[:2]:
                return None
        if result:
            alias, side, box = result
            h, w = gray.shape
            return alias, side, (box[0] / w, box[1] / h, box[2] / w, box[3] / h)
    except ValueError:
        return None
    return None
