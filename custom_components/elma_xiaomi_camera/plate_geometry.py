"""Bounded local plate geometry. No text recognition or retained source pixels."""

from math import ceil, sqrt

import numpy as np
from PIL import Image


def _components(gray, threshold):
    """Find bright connected regions by linking overlapping runs on adjacent rows."""
    # Preserve every edge pixel up to 1080p. For larger selections only the
    # initial search is subsampled. All boundary fits use the original image.
    scale = max(1, ceil(sqrt(gray.size / 2_100_000)))
    white = gray[::scale, ::scale] >= threshold
    span = white.shape[1] + 1
    padded = np.pad(white, ((0, 0), (1, 1)))
    changes = padded[:, :-1] != padded[:, 1:]
    if np.count_nonzero(changes) > 160_000:
        raise ValueError
    starts, ends = np.flatnonzero(changes).reshape(-1, 2).T
    if not starts.size:
        return
    # Strict overlap across neighboring rows, 4-connected.
    left = np.searchsorted(ends, starts - span, side="right")
    right = np.searchsorted(starts, ends - span, side="left")
    counts = right - left
    idx = np.arange(len(starts))
    part = idx.copy()
    below = np.repeat(idx, counts)
    above = (
        left[below]
        + np.arange(len(below))
        - np.repeat(np.cumsum(counts) - counts, counts)
    )
    # Link the larger root to the smaller one, then compress paths in parallel.
    for _ in range(16):
        a, b = part[below], part[above]
        different = a != b
        if not np.any(different):
            break
        a, b = a[different], b[different]
        np.minimum.at(part, np.maximum(a, b), np.minimum(a, b))
        for _ in range(3):
            part = part[part]
    else:
        raise ValueError
    areas = np.bincount(part, weights=ends - starts) * scale**2
    groups = np.flatnonzero((areas > 420) & (areas < 180000))
    if len(groups) > 128:
        raise ValueError
    for group in groups:
        keep = part == group
        y, x = np.divmod(starts[keep], span)
        width = ends[keep] - starts[keep]
        x = np.r_[x, x + width - 1] * scale + 0.5
        y = np.tile(y, 2) * scale + 0.5
        # The four extrema along diagonal axes seed the edge fits even when
        # a dark glyph, country band or screw divides a row into several runs.
        pts = np.c_[x, y]
        quad = pts[
            [np.argmin(x + y), np.argmax(x - y), np.argmax(x + y), np.argmin(x - y)]
        ]
        size = np.linalg.norm(quad - np.roll(quad, -1, 0), axis=1)
        yield quad, size


def _edge_fit(roi, quad, threshold):
    """Refine each side against actual brightness crossings in the full image."""
    # Clockwise sides give inward-facing unit normals in image coordinates.
    end = np.roll(quad, -1, 0)
    length = np.linalg.norm(end - quad, axis=1)
    unit = (end - quad) / length[:, None]
    toward = np.stack([-unit[:, 1], unit[:, 0]], axis=-1)
    # Probe strips across each side, staying clear of rounded corners.
    rad = int(np.clip(round(length[::2].mean() / 38), 4, 12))
    frac = np.linspace(0.09, 0.91, 47)
    center = quad[:, None, :] + frac[None, :, None] * (end - quad)[:, None, :]
    sample = (
        center[:, :, None, :]
        + np.arange(-rad, rad + 1)[None, None, :, None] * toward[:, None, None, :]
    )
    x, y = np.moveaxis(np.floor(sample).astype(np.int32), -1, 0)
    gray = roi[y.clip(0, len(roi) - 1), x.clip(0, roi.shape[1] - 1)]
    valid = (x >= 0) & (x < roi.shape[1]) & (y >= 0) & (y < len(roi))
    gray = np.where(valid, gray, 0).astype(np.float32)
    up = (gray[:, :, :-1] < threshold) & (gray[:, :, 1:] >= threshold)
    offset = np.arange(-rad, rad)[None, None, :] + np.divide(
        threshold - gray[:, :, :-1], np.maximum(1, np.diff(gray, axis=-1))
    )
    where = np.argmin(np.where(up, np.abs(offset), 1e5), axis=-1)
    d = np.take_along_axis(offset, where[:, :, None], axis=-1)[:, :, 0]
    good = up.any(axis=-1)
    # Fit offset = intercept + slope * fraction along the side. Trim outliers
    # from such details as a plate holder protruding past the right edge.
    for _ in range(3):
        count = good.sum(axis=1)
        if np.any(count < 18):
            return
        tx = np.sum(good * frac, axis=1) / count
        td = np.sum(good * d, axis=1) / count
        z = frac[None, :] - tx[:, None]
        b = np.sum(good * z * d, axis=1) / np.sum(good * z * z, axis=1)
        a = td - tx * b
        good &= np.abs(d - a[:, None] - frac * b[:, None]) < 1.5
    if np.any(good.sum(axis=1) < 22):
        return
    # Intersect neighboring fitted lines. Reject folded quadrilaterals and
    # extrapolations that wander beyond the measured edge strips.
    start = quad + toward * a[:, None]
    finish = end + toward * (a + b)[:, None]
    v = finish - start
    prev = np.roll(v, 1, 0)
    delta = np.roll(start, 1, 0) - start

    def cross(a, b):
        return a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]

    denom = cross(v, prev)
    if np.any(denom >= 0):
        return
    q = start + v * (cross(delta, prev) / denom)[:, None]
    if np.max(abs(q - quad)) > rad * 1.5:
        return
    return np.clip(q, [0.0, 0.0], [roi.shape[1], roi.shape[0]])


def rectify(gray, q, w, h):
    """Sample the inverse projective transform at pixel centers with Pillow."""
    left, top = np.maximum(0, np.floor(q.min(0)).astype(int) - 2)
    right, bottom = np.ceil(q.max(0)).astype(int) + 2
    q = q - (left, top)
    gray = gray[top:bottom, left:right]
    g, j = np.linalg.solve(
        np.stack([q[1] - q[2], q[3] - q[2]], axis=1), q[0] - q[1] + q[2] - q[3]
    )
    coeffs = [
        *np.stack(
            [(q[1] * (1 + g) - q[0]) / w, (q[3] * (1 + j) - q[0]) / h, q[0]], axis=1
        ).ravel(),
        g / w,
        j / h,
    ]
    return np.asarray(
        Image.fromarray(gray).transform(
            (w, h), Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC
        )
    )


def refit(gray, quad, threshold, minimum, maximum, min_height):
    """Refine the same candidate locally. Never expand the search to another plate."""
    q = _edge_fit(gray, quad, threshold)
    if q is None or np.max(np.abs(q - quad)) > 3:
        return None
    edges = np.roll(q, -1, 0) - q
    lengths = np.linalg.norm(edges, axis=1).reshape(2, 2)
    width, height = map(round, lengths.mean(axis=0))
    if (
        not minimum <= width <= maximum
        or height < min_height
        or not 3.5 * height <= width <= 6.2 * height
        or np.any(lengths.min(0) < 0.70 * lengths.max(0))
        or np.any(abs(edges[::2, 1]) > 0.55 * width)
        or np.any(abs(edges[1::2, 0]) > 0.65 * height)
    ):
        return None
    try:
        return q, rectify(gray, q, width, height)
    except np.linalg.LinAlgError:
        return None


def quadrilaterals(gray, area, minimum, maximum, min_height, *, low_light=False):
    """Return source corners TL, TR, BR, BL and a level plate at native scale."""
    left, top, right, bottom = area
    roi = gray[top:bottom, left:right]
    tried = 0
    seen = []
    # A compressed border can cross several gray levels. Only the geometry
    # search uses these thresholds. The full-resolution ink test is separate.
    levels = (90, 120, 168, 64, 52) if low_light else (90, 120, 168, 64)
    for threshold in levels:
        for rough, sizes in _components(roi, threshold):
            w, h = sizes.reshape(2, 2).mean(axis=0)
            if (
                not minimum - 8 <= w <= maximum + 8
                or not 10 <= h <= 240
                or not 3.1 <= w / h <= 7.2
                or min(sizes[1::2]) < 0.62 * h
                or min(sizes[::2]) < 0.82 * w
                or rough[1][0] - rough[0][0] < 0.82 * w
            ):
                continue
            tried += 1
            if tried > 40:
                raise ValueError
            q = _edge_fit(roi, rough, threshold)
            if q is None:
                continue
            edges = np.roll(q, -1, 0) - q
            lengths = np.linalg.norm(edges, axis=1).reshape(2, 2)
            width, height = map(round, lengths.mean(axis=0))
            if (
                not minimum <= width <= maximum
                or height < min_height
                or not 3.5 * height <= width <= 6.2 * height
                or np.any(lengths.min(0) < 0.70 * lengths.max(0))
                or np.any(abs(edges[::2, 1]) > 0.55 * width)
                or np.any(abs(edges[1::2, 0]) > 0.65 * height)
            ):
                continue
            if any(np.max(abs(q - other)) <= 1.5 for other in seen):
                continue
            if len(seen) >= 16:
                raise ValueError
            seen.append(q)
            try:
                crop = rectify(roi, q, width, height)
            except np.linalg.LinAlgError:
                continue
            yield q + (left, top), crop
