"""Offline MISS framing and session prototype for synthetic sources only."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from enum import IntEnum
from secrets import randbelow
from struct import Struct

_HEADER = Struct("<IIIIQ8x")
_PREFIX_SIZE = 8
MAX_VIDEO_BYTES = 2 * 1024 * 1024
MAX_AUDIO_BYTES = 64 * 1024
MAX_VIEWERS = 4
QUEUE_BYTES = 2 * MAX_VIDEO_BYTES
QUEUE_FRAMES = 16


class FrameError(ValueError):
    """Reject malformed or unsupported synthetic records without echoing input."""


class FeedError(RuntimeError):
    """A subscription cannot continue."""


class Codec(IntEnum):
    H264 = 4
    HEVC = 5
    PCMA = 1027
    OPUS = 1032

    @property
    def video(self) -> bool:
        return self in (Codec.H264, Codec.HEVC)


@dataclass(frozen=True, slots=True)
class Frame:
    codec: Codec
    sequence: int
    flags: int
    timestamp_ms: int
    payload: bytes = field(repr=False)


def parse_record(record: bytes) -> Frame:
    """Read one complete synthetic record. The prefix is inert and data opaque."""
    if type(record) is not bytes or len(record) < _HEADER.size:
        raise FrameError("Invalid header")
    size, codec_id, sequence, flags, timestamp = _HEADER.unpack_from(record)
    if size != len(record) - _HEADER.size or size <= _PREFIX_SIZE:
        raise FrameError("Invalid body length")
    try:
        codec = Codec(codec_id)
    except ValueError:
        raise FrameError("Unknown codec") from None
    limit = MAX_VIDEO_BYTES if codec.video else MAX_AUDIO_BYTES
    if size - _PREFIX_SIZE > limit:
        raise FrameError("Frame exceeds track limit")
    return Frame(
        codec, sequence, flags, timestamp, record[_HEADER.size + _PREFIX_SIZE :]
    )


@dataclass(frozen=True, slots=True)
class Delivery:
    """After a discontinuity the consumer must wait for a usable keyframe."""

    frame: Frame
    discontinuity: bool


class Subscription:
    """A single consumer. The event loop owns all queue operations."""

    def __init__(self) -> None:
        self._pending: deque[Delivery] = deque()
        self._ready = asyncio.Event()
        self._error: str | None = None
        self._discontinuity = True
        self.pending_bytes = 0
        self.dropped = 0

    def _reset(self) -> None:
        self.dropped += len(self._pending)
        self._pending.clear()
        self.pending_bytes = 0
        self._ready.clear()
        self._discontinuity = True

    def _close(self, reason: str) -> None:
        self._reset()
        self._error = reason
        self._ready.set()

    def _push(self, frame: Frame, gap: bool) -> None:
        size = len(frame.payload)
        if (
            len(self._pending) >= QUEUE_FRAMES
            or self.pending_bytes + size > QUEUE_BYTES
        ):
            self._reset()
        self._pending.append(Delivery(frame, self._discontinuity or gap))
        self._discontinuity = False
        self.pending_bytes += size
        self._ready.set()

    async def receive(self) -> Delivery:
        """Wait for the next frame, or fail when the session ends."""
        while not self._pending:
            if self._error:
                raise FeedError(self._error)
            await self._ready.wait()
        item = self._pending.popleft()
        self.pending_bytes -= len(item.frame.payload)
        if not self._pending:
            self._ready.clear()
        return item


Source = Callable[[], AbstractAsyncContextManager[AsyncIterator[bytes]]]


class MediaHub:
    """Share one synthetic source for one camera, view and quality profile."""

    def __init__(
        self,
        source: Source,
        *,
        audio: bool = False,
        timeout: float = 10,
        retries: int = 3,
    ) -> None:
        if (
            type(audio) is not bool
            or type(timeout) not in (int, float)
            or not 0 < timeout <= 60
            or type(retries) is not int
            or not 0 <= retries <= 6
        ):
            raise ValueError("Invalid session limits")
        self._source = source
        self._timeout = timeout
        self._retries = retries
        self._audio = audio
        self._lock = asyncio.Lock()
        self._viewers: set[Subscription] = set()
        self._reader: asyncio.Task[None] | None = None
        self._closed = False
        self.reconnects = 0
        self.timeouts = 0
        self.missing = 0
        self.stale = 0

    @property
    def viewer_count(self) -> int:
        return len(self._viewers)

    @asynccontextmanager
    async def subscribe(self) -> AsyncIterator[Subscription]:
        """The first viewer opens the source and the last one releases it."""
        async with self._lock:
            if self._closed or (self._reader and self._reader.done()):
                raise FeedError("Session unavailable")
            if len(self._viewers) >= MAX_VIEWERS:
                raise FeedError("Viewer limit reached")
            viewer = Subscription()
            self._viewers.add(viewer)
            if self._reader is None:
                self._reader = asyncio.create_task(self._run())
        try:
            yield viewer
        finally:
            async with self._lock:
                self._viewers.discard(viewer)
                viewer._close("Subscription ended")
                if not self._viewers:
                    await self._stop()

    async def _stop(self) -> None:
        if self._reader:
            self._reader.cancel()
            await asyncio.gather(self._reader, return_exceptions=True)
            self._reader = None

    async def aclose(self) -> None:
        """Disable new subscriptions and wake pending readers on unload."""
        async with self._lock:
            self._closed = True
            for viewer in self._viewers:
                viewer._close("Session closed")
            self._viewers.clear()
            await self._stop()

    async def _run(self) -> None:
        # Report a fixed status to viewers. _stop retrieves task exceptions
        # without logging any upstream text or forwarding it to subscribers.
        reason = "Source failed"
        try:
            reason = await self._run_sessions()
        except asyncio.CancelledError:
            reason = "Session cancelled"
            raise
        finally:
            for viewer in self._viewers:
                viewer._close(reason)

    async def _run_sessions(self) -> str:
        for attempt in range(self._retries + 1):
            try:
                if attempt:
                    # A finite budget per viewing session also bounds flapping.
                    delay = 0.05 * 2 ** (attempt - 1)
                    await asyncio.sleep(delay * (1 + randbelow(26) / 100))
                    self.reconnects += 1
                await self._session()
            except PermissionError:
                return "Access denied"
            except FrameError:
                return "Invalid media"
            except TimeoutError:
                self.timeouts += 1
            except (ConnectionError, EOFError):
                pass
            if self._closed:
                return "Source failed"
            for viewer in self._viewers:
                viewer._reset()
        return "Source unavailable"

    async def _session(self) -> None:
        stack = AsyncExitStack()
        try:
            async with asyncio.timeout(self._timeout):
                records = await stack.enter_async_context(self._source())
            await self._read(records)
        finally:
            released = False
            try:
                async with asyncio.timeout(self._timeout):
                    await stack.aclose()
                released = True
            finally:
                # A source with an uncertain release cannot safely be reopened.
                if not released:
                    self._closed = True

    async def _read(self, records: AsyncIterator[bytes]) -> None:
        clock = asyncio.get_running_loop().time
        deadline = {True: clock() + self._timeout}
        if self._audio:
            deadline[False] = deadline[True]
        previous: dict[bool, tuple[int, int, Codec]] = {}
        while True:
            # Even a fixture with immediately available data must be cancellable.
            await asyncio.sleep(0)
            end = min(deadline.values())
            if clock() >= end:
                raise TimeoutError
            async with asyncio.timeout_at(end):
                try:
                    record = await anext(records)
                except StopAsyncIteration:
                    raise EOFError from None
            if clock() >= end:
                raise TimeoutError
            frame = parse_record(record)
            track = frame.codec.video
            if track not in deadline:
                continue
            gap = False
            if track in previous:
                sequence, timestamp, codec = previous[track]
                delta = (frame.sequence - sequence) % (1 << 32)
                if delta == 0 or delta >= 1 << 31:
                    self.stale += 1
                    continue
                self.missing += delta - 1
                gap = (
                    delta > 1 or frame.timestamp_ms < timestamp or frame.codec != codec
                )
            previous[track] = frame.sequence, frame.timestamp_ms, frame.codec
            deadline[track] = clock() + self._timeout
            for viewer in self._viewers:
                viewer._push(frame, gap)
