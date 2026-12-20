"""Shared, on-demand producer. Readers own their own bounded delivery windows."""

import asyncio
import time
from collections import deque
from contextlib import asynccontextmanager

from .consumer import GrantBroker, Peer
from .miss import Codec, MissError, open_miss
from .session import Session, SessionError

MAX_RECORDS = 64
MAX_BYTES = 4 << 20
RENEW_AFTER = 3600


def random_access(frame):
    """Recognize complete Annex B HEVC IDR/BLA/CRA or AVC IDR access units."""
    if not frame.codec.video:
        return False
    data = frame.payload
    i = 0
    for _ in range(128):
        i = data.find(b"\0\0\1", i)
        if i < 0 or i + 4 >= len(data):
            return False
        i += 3
        if data[i] & 128:
            return False
        if frame.codec == Codec.HEVC:
            if 16 <= (data[i] >> 1) & 63 <= 21 and data[i + 1] & 7:
                return True
        elif data[i] & 31 == 5:
            return True
    return False


class Reader:
    def __init__(self, *, monitor=False):
        self.monitor = monitor
        self.generation = self.drops = self.size = 0
        self.waiting = True
        self.queue = deque()
        self.ready = asyncio.Event()
        self.closed = False

    def reset(self):
        self.drops += len(self.queue)
        self.size = 0
        self.queue.clear()
        self.waiting = True
        self.generation += 1

    def offer(self, frame, key):
        if self.monitor and not frame.codec.video:
            return
        length = len(frame.payload)
        limit = 8 if self.monitor else MAX_RECORDS
        if self.size + length > MAX_BYTES or len(self.queue) >= limit:
            if not frame.codec.video:
                self.drops += 1
                return
            self.reset()
        if self.waiting and not key or length > MAX_BYTES:
            self.drops += 1
            return
        self.waiting = False
        self.size += length
        self.queue.append((time.monotonic(), frame) if self.monitor else frame)
        self.ready.set()

    def __aiter__(self):
        return self

    async def __anext__(self):
        while not self.queue:
            if self.closed:
                raise StopAsyncIteration
            self.ready.clear()
            await self.ready.wait()
        item = self.queue.popleft()
        self.size -= len((item[1] if self.monitor else item).payload)
        return item

    def close(self):
        self.reset()
        self.closed = True
        self.ready.set()


class Hub:
    """One camera session per live source. Renew using fresh per-open grants."""

    def __init__(
        self,
        host,
        did,
        service,
        quality=2,
        audio=True,
        *,
        channel=0,
        model="isa.camera.700sa",
        grant=None,
        idle=8,
        require_view=False,
    ):
        self.host, self._did, self._service = host, did, service
        self.model = model
        self.quality, self.audio, self.channel = quality, audio, channel
        self._grant = grant or self._authorize
        self._idle = idle
        self._runner = self._timer = None
        self._closed = False
        self._readers = set()
        self._source_audio = None
        self.control_epoch = 0
        self._restart = asyncio.Event()
        self._active = None
        self._stream = None
        self._command_owner = None
        self._speaker = None
        self._viewing = not require_view
        self.generation = self.retries = self.frames = self.audio_packets = 0
        self.last_video = 0.0
        self.last_error = None
        self.mode = None
        self.metrics = {}

    async def _authorize(self):
        from .binding import selected_id

        if await selected_id(self.host) != self._did:
            raise SessionError()
        region = self._service.region
        broker = GrantBroker(
            self._service,
            Peer(self._did, self.model, region, None),
            time.monotonic() + 3660,
        )
        return await Session.request(self._did, region, broker)

    @property
    def streaming(self):
        return self._active is not None and time.monotonic() - self.last_video < 8

    def set_viewing(self, active: bool):
        """A still-image subscription alone must never enable HA controls."""
        self._viewing = active is True
        if not self._viewing and self._speaker and not self._speaker.cancelling():
            self._speaker.cancel()

    def control_session(self, *, stop=False):
        """Return only this open session. A command must never start a new view."""
        if self._stream is None or (
            not stop
            and (
                self._closed
                or not any(not getattr(r, "monitor", False) for r in self._readers)
                or not self.streaming
                or not self._viewing
                or time.monotonic() - self.last_video > 2
                or self._restart.is_set()
                or not self.last_video
            )
        ):
            raise MissError("control", "open_live_view")
        return self._stream

    @asynccontextmanager
    async def control(self, *, speaker=False):
        """Exclusive access. Never queue a gesture for later or retry it."""
        stream = self.control_session()
        if self._command_owner is not None:
            raise MissError("control", "busy")
        self._command_owner = asyncio.current_task()
        if speaker:
            self._speaker = self._command_owner
        else:
            # Odd while PTZ or a preset may move the view, even during setup.
            self.control_epoch += 1
        try:
            yield stream
        finally:
            if not speaker:
                self.control_epoch += 1
            self._speaker = self._command_owner = None

    @asynccontextmanager
    async def _live_session(self, stream):
        self._stream = stream
        self.last_video = 0.0
        try:
            yield
        finally:
            self._stream = None
            # The speaker task must release the channel before MISS closes.
            task = self._speaker
            if task is not None:
                if not task.cancelling():
                    task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    def reconnect(self):
        """Renew this client's session only. Never reboot a device."""
        self._restart.set()
        if self._active and not self._active.cancelling():
            self._active.cancel()

    def _expire(self):
        self._timer = None
        if not self._readers:
            self._cancel_runner()

    def _cancel_runner(self):
        runner = self._runner
        if not runner or runner.cancelling():
            return
        # _run is awaiting the producer. A second cancellation would interrupt
        # its bounded stop. It checks for shutdown and readers after cleanup.
        if self._active and self._active.cancelling():
            return
        runner.cancel()
        runner.add_done_callback(self._retire_runner)

    def _retire_runner(self, runner):
        # A worker cancelled before its first instruction never runs its finally.
        if self._runner is runner:
            self._runner = None

    @asynccontextmanager
    async def subscribe(self, *, monitor=False):
        if self._runner and self._runner.cancelling():
            await asyncio.shield(asyncio.gather(self._runner, return_exceptions=True))
        if self._closed or len(self._readers) >= 12:
            raise RuntimeError("Camera reader unavailable")
        if self._timer:
            self._timer.cancel()
            self._timer = None
        reader = Reader(monitor=monitor)
        self._readers.add(reader)
        if not self._runner:
            self._runner = asyncio.create_task(self._run())
        elif self._source_audio is False and self.audio and not monitor:
            # A viewer needs audio on a previously silent background session.
            self.reconnect()
        elif monitor and self._source_audio and all(r.monitor for r in self._readers):
            # Replacing a viewer during its idle grace period.
            self.reconnect()
        try:
            yield reader
        finally:
            reader.close()
            self._readers.discard(reader)
            if (
                self._source_audio
                and not monitor
                and self._readers
                and all(r.monitor for r in self._readers)
                and not self._closed
            ):
                self.reconnect()
            if not self._readers and self._speaker and not self._speaker.cancelling():
                self._speaker.cancel()
            if monitor and not self._readers:
                self._expire()
            elif not self._readers and not self._closed and not self._timer:
                self._timer = asyncio.get_running_loop().call_later(
                    self._idle, self._expire
                )

    async def _produce(self):
        renew_at = time.monotonic() + RENEW_AFTER
        session = await self._grant()
        self._source_audio = self.audio and any(not r.monitor for r in self._readers)
        async with (
            open_miss(
                self.host,
                session,
                channel=self.channel,
                quality=self.quality,
                audio=self._source_audio,
                model=self.model,
            ) as stream,
            self._live_session(stream),
        ):
            self.generation += 1
            self.mode = stream.mode
            self.last_video = 0.0
            video_deadline = time.monotonic() + 12
            key_deadline = video_deadline
            gaps = 0
            reference = overdue = None
            while True:
                frame = await stream.read()
                if stream.mode == "udp":
                    current = stream.counters().get("udp_discontinuities", 0)
                    if current != gaps:
                        for reader in self._readers:
                            reader.reset()
                        gaps = current
                now = time.monotonic()
                if frame.codec.video:
                    if frame.timestamp_ms:
                        offset = now - frame.timestamp_ms / 1000
                        reference = (
                            offset if reference is None else min(reference, offset)
                        )
                        if offset - reference > 4:
                            # Flush lagging pictures from viewers. Allow a short
                            # period to catch up before renewing this feed.
                            if overdue is None:
                                overdue = now
                                for reader in self._readers:
                                    reader.reset()
                            elif now - overdue > 2:
                                raise MissError("media", "video_lag")
                            continue
                        overdue = None
                    self.frames += 1
                    self.last_video = now
                    self.last_error = None
                    video_deadline = now + 10
                else:
                    self.audio_packets += 1
                    if now > video_deadline:
                        raise MissError("media", "video_timeout")
                key = random_access(frame)
                if key:
                    key_deadline = now + 15
                    self.metrics = stream.counters()
                elif now > key_deadline:
                    raise MissError("media", "keyframe_timeout")
                for reader in self._readers:
                    reader.offer(frame, key)
                if now >= renew_at:
                    # Retire only this client before the local session deadline.
                    self._restart.set()
                    return
                if (self.frames + self.audio_packets) % 16 == 0:
                    await asyncio.sleep(0)

    async def _run(self):
        failure_count = 0
        try:
            while not self._closed:
                start = self.frames
                self._restart.clear()
                self._active = asyncio.create_task(self._produce())
                try:
                    await self._active
                except asyncio.CancelledError:
                    if self._closed or asyncio.current_task().cancelling():
                        raise
                except MissError as exc:
                    self.last_error = exc.reason
                except SessionError as exc:
                    self.last_error = "authorization"
                    if getattr(exc, "category", None) == "session" or getattr(
                        exc, "reason", ""
                    ) in {
                        "expired",
                        "api_401",
                        "http_401",
                        "session",
                        "invalid_session",
                    }:
                        self.last_error = "reauth"
                except Exception:  # noqa: BLE001 - never disclose an unexpected vendor error
                    # Never include request bodies, exception text or keys in HA logs.
                    self.last_error = "connection"
                finally:
                    self._active = None
                    self._source_audio = None
                    for reader in self._readers:
                        reader.reset()
                if self._closed or not self._readers:
                    return
                self.retries += 1
                failure_count = (
                    0 if self.frames - start > 40 else min(6, failure_count + 1)
                )
                delay = (
                    300 if self.last_error == "reauth" else min(60, 2**failure_count)
                )
                try:
                    async with asyncio.timeout(delay):
                        await self._restart.wait()
                except TimeoutError:
                    pass
        finally:
            self._runner = None
            if (
                self._readers
                and not self._closed
                and not asyncio.current_task().cancelling()
            ):
                self._runner = asyncio.create_task(self._run())

    async def close(self):
        self._closed = True
        if self._timer:
            self._timer.cancel()
        for reader in self._readers:
            reader.close()
        if self._runner:
            self._cancel_runner()
            await asyncio.shield(asyncio.gather(self._runner, return_exceptions=True))
