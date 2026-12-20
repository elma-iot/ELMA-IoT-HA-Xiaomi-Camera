"""One fixed lane, using only enrolled vehicle aliases and normalized geometry.

The caller supplies fresh capture times on one monotonic clock and must reset on
stream changes. Neither plate text nor frames belong here. Geometry cannot prove
that a newly timestamped video is live or that a camera has stayed fixed.
"""

from math import hypot

Box = tuple[float, float, float, float]
Observation = tuple[str, str, Box]
_ALIASES = tuple(f"vehicle_{number}" for number in range(1, 17))
_SIDES = ("front", "rear")

# Conservative thresholds for a slow driveway approach at 3–4 observations/s.
_MAX_GAP = 0.8
_MAX_STILL = 1.0
_MAX_TRACK = 10.0
_ZONE_TIME = 0.15
_ZONE_PROGRESS = 0.012
_JITTER = 0.006
_CLEAR = 2.0
_COOLDOWN = 30.0


def _valid(box: object) -> bool:
    return (
        type(box) is tuple
        and len(box) == 4
        and all(type(v) in (int, float) and 0 <= v <= 1 for v in box)
        and box[0] < box[2]
        and box[1] < box[3]
    )


def _center(box: Box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def _inside(box: Box, x: float, y: float) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


class Approach:
    """Confirm one outside-to-arrival crossing. Keep this instance on reconnect."""

    def __init__(self, side: str, outside: Box, approach: Box) -> None:
        if type(side) is not str or side not in (*_SIDES, "either"):
            raise ValueError("Invalid plate side")
        if not _valid(outside) or not _valid(approach):
            raise ValueError("Expected normalized rectangles")
        if not any(
            outside[i + 2] < approach[i] or approach[i + 2] < outside[i] for i in (0, 1)
        ):
            raise ValueError("Separate the two zones with a gap")
        self._side = side
        self._outside = outside
        self._approach = approach
        self._x, self._y = _center(outside)
        x, y = _center(approach)
        dx, dy = x - self._x, y - self._y
        self._distance = hypot(dx, dy)
        self._dx, self._dy = dx / self._distance, dy / self._distance
        self._last: float | None = None
        self._cooldown: dict[str, float] = {}
        self._clear_since: float | None = None
        self._blocked = False
        self._vehicle: tuple[str, str] | None = None

    def reset(self) -> None:
        """Drop partial evidence. Preserve the clock watermark and any cooldown."""
        self._vehicle = None
        self._blocked = True
        self._clear_since = None

    def _absent(self, now: float) -> None:
        if self._vehicle is not None:
            # Allow one missed frame only after leaving evidence in the first
            # zone. The next actual match must still meet the freshness bound.
            if self._armed and self._near is None and not self._missed:
                self._missed = True
                return
            self.reset()
        if self._blocked:
            if self._clear_since is None:
                self._clear_since = now
            if now - self._clear_since >= _CLEAR:
                self._blocked = False

    def observe(
        self, now: float, observation: Observation | None
    ) -> tuple[str, str] | None:
        """Accept one capture, returning an alias and actual side on arrival only.

        None means a processed frame with no confident match. A lost stream is
        a discontinuity, never evidence of an empty lane.
        """
        if (
            type(now) not in (int, float)
            or not 0 <= now <= 2**53
            or (self._last is not None and now <= self._last)
        ):
            self.reset()
            return None
        if self._last is not None and now - self._last > _MAX_GAP:
            self.reset()
        self._last = now
        if observation is None:
            self._absent(now)
            return None
        self._clear_since = None
        if self._blocked:
            return None
        if type(observation) is not tuple or len(observation) != 3:
            self.reset()
            return None
        alias, side, box = observation
        if (
            type(alias) is not str
            or alias not in _ALIASES
            or now < self._cooldown.get(alias, 0.0)
            or type(side) is not str
            or side not in (*_SIDES, "view")
            or self._side not in ("either", side)
            or not _valid(box)
        ):
            self.reset()
            return None

        x, y = _center(box)
        # Project the plate center along the configured lane. A larger box or
        # movement perpendicular to the lane never establishes inward travel.
        pos = (x - self._x) * self._dx + (y - self._y) * self._dy
        outside = _inside(self._outside, x, y)
        if self._vehicle is None:
            if not outside:
                # Already near the gate or leaving. Require a clear lane first.
                self.reset()
                return None
            self._vehicle = (alias, side)
            self._start = self._last_match = self._moved_at = now
            self._origin = self._peak = self._mark = pos
            self._armed = self._missed = self._crossing = False
            self._near: float | None = None
            return None

        if (
            self._vehicle != (alias, side)
            or now - self._last_match > _MAX_GAP
            or now - self._start > _MAX_TRACK
            or now - self._moved_at > _MAX_STILL
            or pos < self._peak - _JITTER
        ):
            self.reset()
            return None
        self._last_match = now
        self._peak = max(pos, self._peak)
        if pos - self._mark >= _ZONE_PROGRESS:
            self._mark, self._moved_at = pos, now

        if outside:
            if self._crossing:
                self.reset()
            elif (
                now - self._start >= _ZONE_TIME and pos - self._origin >= _ZONE_PROGRESS
            ):
                self._armed = True
            return None
        if not self._armed:
            self.reset()
            return None
        self._crossing = True
        if not _inside(self._approach, x, y):
            # The gap is traversable only within the lane between the boxes.
            fraction = pos / self._distance
            lane = tuple(
                a + (b - a) * fraction
                for a, b in zip(self._outside, self._approach, strict=True)
            )
            if (
                self._near is not None
                or not 0 < fraction < 1
                or not _inside(lane, x, y)
            ):
                self.reset()
            return None
        if self._near is None:
            self._near, self._entered = pos, now
            return None
        if (
            now - self._entered >= _ZONE_TIME
            and pos - self._near >= _ZONE_PROGRESS
            and now - self._start >= 0.6
            and pos - self._origin >= max(0.06, self._distance / 4)
        ):
            self._cooldown[alias] = now + _COOLDOWN
            self.reset()
            return alias, side
        return None
