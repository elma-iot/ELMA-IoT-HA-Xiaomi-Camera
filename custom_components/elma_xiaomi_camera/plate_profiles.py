"""Validated local vehicle calibration, independent from HA state and Recorder."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from math import ceil, floor
from pathlib import Path

from .models import MODEL_700SA
from .plate_approach import Approach
from .wire.controls import MOVEMENT_SETTINGS

FOLDER = "elma_xiaomi_camera_plates"
LIMIT = 128 * 1024
AUTO_MOVEMENT = frozenset(MOVEMENT_SETTINGS)
_LABELS = {
    "motion_tracking_enabled": "Motion tracking",
    "human_tracking_enabled": "Human tracking",
    "cruise_enabled": "Pan and tilt cruise",
    "ai_frame_enabled": "AI frame",
}
_INVALID = "Vehicle calibration unavailable or invalid"
_LANE_HINTS = {
    "photo": "Choose a fresh, full camera image before marking the lane.",
    "direction": "Choose the direction the plate moves in the image as the vehicle arrives.",
    "box": "Draw one rectangle around the full path of the arriving plate.",
    "size": "Make the lane wider or longer so the whole plate fits at both ends of its path.",
    "space": "Leave at least 48 × 48 pixels outside the lane, below the timestamp, for a fixed landmark.",
    "texture": "Leave a textured stationary surface such as brickwork outside the lane and below the timestamp.",
}


class AutoLaneIssue(ValueError):
    """Only fixed, panel-safe hints leave automatic lane calibration."""

    def __init__(self, reason):
        self.reason = reason
        self.hint = _LANE_HINTS[reason]
        super().__init__(self.hint)


def view_status(cam):
    """Explain only confirmed blockers. Never equate an unknown value with off."""
    controls = getattr(cam, "controls", None)
    if (
        controls is None
        or controls.last_update_success is not True
        or not controls.data
    ):
        return ["Camera settings are unavailable. Refresh to check again."], False
    if getattr(controls, "pending_view_changes", 0) or getattr(
        controls, "preparing_view", False
    ):
        return ["Checking camera settings…"], False
    data = controls.data
    if data.get("camera_enabled") is False:
        return ["Camera is off. Enable the camera yourself to continue."], False
    if data.get("camera_enabled") is not True:
        return ["Camera power is unconfirmed. Refresh to check again."], False
    missing = [
        label for key, label in _LABELS.items() if type(data.get(key)) is not bool
    ]
    active = [
        f"{label} is on." for key, label in _LABELS.items() if data.get(key) is True
    ]
    if missing:
        return [
            *active,
            "Settings unavailable for "
            + ", ".join(missing)
            + ". Refresh to check again.",
        ], False
    return active, bool(active)


def fixed_view(cam):
    """The hot path runs on every video frame and does no I/O."""
    controls = getattr(cam, "controls", None)
    return bool(
        controls is not None
        and controls.last_update_success is True
        and not getattr(controls, "pending_view_changes", 0)
        and not getattr(controls, "preparing_view", False)
        and controls.data
        and controls.data.get("camera_enabled") is True
        and all(controls.data.get(key) is False for key in AUTO_MOVEMENT)
    )


async def async_prepare(cam, authorize):
    """Prepare after explicit confirmation, never on a list, reload or background poll."""
    controls = getattr(cam, "controls", None)
    if (
        controls is None
        or cam.peer.model != MODEL_700SA
        or controls.identity != cam.identity
    ):
        return False

    def allowed():
        return (
            cam.controls is controls
            and controls.identity == cam.identity
            and cam.peer.model == MODEL_700SA
            and authorize() is True
        )

    return bool(
        allowed()
        and await controls.async_prepare_fixed_view(allowed)
        and allowed()
        and fixed_view(cam)
    )


def _box(values):
    if (
        type(values) not in (list, tuple)
        or len(values) != 4
        or any(type(n) not in (int, float) or not 0 <= n <= 1 for n in values)
        or values[2] <= values[0]
        or values[3] <= values[1]
    ):
        raise ValueError(_INVALID)
    return tuple(values)


def scene_signature(gray, anchor):
    """Sample local contrast at a fixed landmark, without persisting pixels."""
    import numpy as np

    x, y, r, b = _box(anchor)
    h, w = gray.shape
    crop = gray[round(y * h) : round(b * h), round(x * w) : round(r * w)]
    sh, sw = crop.shape
    if sh < 48 or sw < 48:
        raise ValueError("Choose a larger stationary landmark")
    # Compare adjacent patch averages to tolerate a moderate brightness change.
    rows = np.linspace(0, sh, 13, dtype=int)
    cols = np.linspace(0, sw, 13, dtype=int)
    sums = np.add.reduceat(
        np.add.reduceat(crop, rows[:-1], axis=0, dtype=np.int64), cols[:-1], axis=1
    )
    cells = sums / np.outer(np.diff(rows), np.diff(cols))
    diffs = np.concatenate([np.diff(cells, axis=i).ravel() for i in (0, 1)])
    if np.count_nonzero(np.abs(diffs) >= 10) < 36:
        raise ValueError("Choose a textured stationary landmark")
    return np.sign(diffs * (np.abs(diffs) >= 10)).astype(int).tolist()


def scene_matches(gray, profile):
    try:
        seen = scene_signature(gray, profile["anchor"])
    except ValueError:
        return False
    template = profile["scene"]
    return sum(a * b for a, b in zip(seen, template, strict=True)) >= 0.85 * sum(
        map(abs, template)
    )


def _landmark(gray, region):
    """Rank two-axis texture outside the lane, never the timestamp strip."""
    import numpy as np

    h, w = gray.shape
    left, upper, right, lower = region
    top = ceil(h * 0.20)
    strips = (
        (0, top, floor(w * left), h),
        (ceil(w * right), top, w, h),
        (0, top, w, floor(h * upper)),
        (0, max(top, ceil(h * lower)), w, h),
    )
    best = None
    best_score = 0
    has_space = False
    # At most four strips, two scales and a 6-by-5 grid. Align each patch
    # with the same 12-by-12 cell averages used by scene_signature.
    for x0, y0, x1, y1 in strips:
        cells = min(15, max(4, round(h / 72)), (x1 - x0) // 12, (y1 - y0) // 12)
        if cells < 4:
            continue
        has_space = True
        for cell in dict.fromkeys((cells, max(4, cells // 2))):
            size = 12 * cell
            xs = np.unique(np.linspace(x0, x1 - size, 6, dtype=int)).tolist()
            ys = np.unique(np.linspace(y0, y1 - size, 5, dtype=int)).tolist()
            for y in ys:
                for x in xs:
                    crop = gray[y : y + size, x : x + size]
                    grid = crop.reshape(12, cell, 12, cell).mean(axis=(1, 3))
                    edges = np.stack([np.diff(grid, axis=i).ravel() for i in (0, 1)])
                    strong = np.abs(edges) >= 18
                    # Reject flat patches, isolated lines and smooth gradients.
                    if (
                        strong.sum() < 36
                        or strong.sum(axis=1).min() < 8
                        or (edges >= 18).sum(axis=1).min() < 3
                        or (edges <= -18).sum(axis=1).min() < 3
                    ):
                        continue
                    score = np.minimum(np.abs(edges[strong]), 60).sum()
                    # Pixel noise loses contrast when pooled. Reject it even
                    # when many of the smaller cells happen to differ.
                    if score > best_score and grid.std() >= 0.40 * crop.std():
                        best_score = score
                        best = [x / w, y / h, (x + size) / w, (y + size) / h]
    if best is None:
        raise AutoLaneIssue("texture" if has_space else "space")
    return best


def auto_lane(gray, box, direction):
    """Infer two separated zones. A single still cannot establish stationarity."""
    import numpy as np

    if (
        not isinstance(gray, np.ndarray)
        or gray.ndim != 2
        or gray.dtype != np.uint8
        or not 1 <= gray.shape[0] <= 2304
        or not 1 <= gray.shape[1] <= 4096
    ):
        raise AutoLaneIssue("photo")
    if type(direction) is not str or direction not in ("down", "up", "left", "right"):
        raise AutoLaneIssue("direction")
    try:
        region = list(_box(box))
    except ValueError:
        raise AutoLaneIssue("box") from None
    h, w = gray.shape
    axis = 1 if direction in ("down", "up") else 0
    span = region[axis + 2] - region[axis]
    # A whole 96 x 20 plate must fit while its center travels at least the
    # tracker minimum in each zone and across the lane as a whole.
    plate = (96 / w, 20 / h)
    if (
        any(region[i + 2] - region[i] < plate[i] for i in (0, 1))
        or span - plate[axis] < 0.06
        or 0.4 * span - plate[axis] / 2 < 0.012
    ):
        raise AutoLaneIssue("size")
    first, last = region.copy(), region.copy()
    first[axis + 2] = region[axis] + 0.4 * span
    last[axis] = region[axis + 2] - 0.4 * span
    if direction in ("up", "left"):
        first, last = last, first
    anchor = _landmark(gray, region)
    lane = {
        "region": region,
        "outside": first,
        "approach": last,
        "anchor": anchor,
        "scene": scene_signature(gray, anchor),
    }
    validate_lane(lane)
    return lane


def validate_profile(profile, camera_number):
    """Reject changed cameras, ambiguous enrollment and overlapping zones."""
    from .plate_vision import validate_references

    if (
        type(profile) is not dict
        or set(profile)
        != {
            "version",
            "camera",
            "region",
            "outside",
            "approach",
            "anchor",
            "scene",
            "vehicles",
        }
        or type(profile["version"]) is not int
        or profile["version"] != 1
        or type(profile["camera"]) is not int
        or profile["camera"] != camera_number
        or not 1 <= camera_number <= 32
    ):
        raise ValueError(_INVALID)
    validate_lane(profile)
    cars = profile["vehicles"]
    if type(cars) is not dict or not 1 <= len(cars) <= 16:
        raise ValueError(_INVALID)
    validate_references(cars)


def validate_lane(profile):
    """Validate geometry and a fixed landmark before adding any vehicles."""
    if type(profile) is not dict or not {
        "region",
        "outside",
        "approach",
        "anchor",
        "scene",
    }.issubset(profile):
        raise ValueError(_INVALID)
    region, outside, near, anchor = (
        _box(profile[k]) for k in ("region", "outside", "approach", "anchor")
    )
    Approach("either", outside, near)
    for zone in [outside, near]:
        if any(zone[i] < region[i] or zone[i + 2] > region[i + 2] for i in (0, 1)):
            raise ValueError("Keep both arrival zones inside the search rectangle")
    if not any(
        anchor[i + 2] <= region[i] or region[i + 2] <= anchor[i] for i in (0, 1)
    ):
        raise ValueError("Select a stationary landmark outside the search rectangle")
    scene = profile["scene"]
    if (
        type(scene) is not list
        or len(scene) != 264
        or not all(type(x) is int and -1 <= x <= 1 for x in scene)
        or sum(map(abs, scene)) < 36
    ):
        raise ValueError(_INVALID)


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError(_INVALID)
    return result


def _read(directory, number):
    try:
        directory = Path(directory)
        path = directory / f"camera_{number}.json"
        info = path.lstat()
        if (
            not stat.S_ISDIR(directory.lstat().st_mode)
            or not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or not 0 < info.st_size <= LIMIT
            or (os.name == "posix" and info.st_mode & 0o077)
        ):
            raise ValueError(_INVALID)
        fd = os.open(
            path,
            os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0),
        )
        with os.fdopen(fd, "rb") as handle:
            if not os.path.samestat(info, os.fstat(fd)):
                raise ValueError(_INVALID)
            raw = handle.read(LIMIT + 1)
        if len(raw) != info.st_size:
            raise ValueError(_INVALID)
        profile = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
        validate_profile(profile, number)
        return hashlib.sha256(raw).hexdigest(), profile
    except (
        OSError,
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        OverflowError,
        RecursionError,
    ):
        raise ValueError(_INVALID) from None


def camera_number(cam):
    """Validate the integration's internal camera label, never a display name."""
    name = getattr(cam, "name", None)
    if type(name) is not str:
        raise ValueError(_INVALID)
    match = re.fullmatch(r"Camera ([1-9]|[12][0-9]|3[0-2])", name)
    if not match:
        raise ValueError(_INVALID)
    return int(match[1])


async def async_read(hass, cam):
    if not hasattr(cam, "identity"):
        # Legacy standalone fixtures have no device identity. Never use their
        # numbered files for a real device, even if its private store is empty.
        number = camera_number(cam)
        return await hass.async_add_executor_job(
            _read, hass.config.path(FOLDER), number
        )
    from .plate_store import async_open

    digest, profile = await async_open(hass, cam)
    if digest is None:
        raise ValueError(_INVALID)
    return digest, profile


def has_single_view(profile):
    """A mixed calibration also needs monitoring independent of plate side."""
    return any("view" in refs for refs in profile["vehicles"].values())


async def async_profile_info(hass, cam):
    """Keep the original pair for legacy profiles. Flag single views in the same read."""
    digest, profile = await async_read(hass, cam)
    aliases = sorted(profile["vehicles"], key=lambda s: int(s[8:]))
    if has_single_view(profile):
        return digest, aliases, True
    return digest, aliases
