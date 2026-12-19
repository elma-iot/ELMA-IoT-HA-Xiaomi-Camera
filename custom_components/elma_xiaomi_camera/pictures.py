"""One bounded, on-demand video decoder per JPEG preview, shared by all viewers."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from fractions import Fraction

import av

from .playback import PlaybackError
from .wire.hub import random_access

VIDEO = {4: "h264", 5: "hevc"}
MAX_PIXELS = 4_194_304
MAX_PACKET = 2 << 20
MAX_READERS = 12
MAX_AGE = 2.0


class VideoDecoder:
    """Decode complete access units in order, resetting on every discontinuity."""

    def __init__(self):
        self._codec = None
        self._generation = None
        self._decoder = None

    def decode(self, frame, generation):
        codec = VIDEO.get(frame.codec)
        if not codec or not 0 < len(frame.payload) <= MAX_PACKET:
            self._decoder = None
            return []
        if (codec, generation) != (self._codec, self._generation):
            self._decoder = None
            self._codec, self._generation = codec, generation
        if self._decoder is None and not random_access(frame):
            return []
        try:
            with av.logging.Capture(local=True):
                if self._decoder is None:
                    context = av.CodecContext.create(codec, "r")
                    context.thread_count = 1
                    context.options = {
                        "max_pixels": str(MAX_PIXELS),
                        "err_detect": "explode",
                        "log_level_offset": "128",
                    }
                    context.open()
                    if context.options:
                        raise PlaybackError("Required decoder settings unavailable")
                    self._decoder = context
                images = self._decoder.decode(av.Packet(frame.payload))
            if all(
                not image.is_corrupt and 0 < image.width * image.height <= MAX_PIXELS
                for image in images
            ):
                return images
        except (av.FFmpegError, ValueError, OverflowError):
            pass
        self._decoder = None
        return []


def preview_size(image):
    """Preserve aspect ratio and cap compatibility output at 720p."""
    scale = min(1, 1280 / image.width, 720 / image.height)
    return max(2, int(image.width * scale) & ~1), max(2, int(image.height * scale) & ~1)


class JpegEncoder:
    """Decode dependencies at source rate, converting only frames due for display."""

    def __init__(self, fps: int):
        self._decoder = VideoDecoder()
        self._encoder = None
        self._tick = 0
        self._due = 0.0
        self._interval = 1 / fps

    def push(self, frame, generation):
        images = self._decoder.decode(frame, generation)
        now = time.monotonic()
        if not images or now < self._due:
            return None
        image = images[-1]
        width, height = preview_size(image)
        try:
            with av.logging.Capture(local=True):
                encoder = self._encoder
                if not encoder or (encoder.width, encoder.height) != (width, height):
                    encoder = av.CodecContext.create("mjpeg", "w")
                    encoder.width = width
                    encoder.height = height
                    encoder.pix_fmt = "yuvj420p"
                    encoder.time_base = Fraction(1, 1000)
                    encoder.thread_count = 1
                    encoder.options = {"qmin": "4", "qmax": "9"}
                    encoder.open()
                    self._encoder = encoder
                image = image.reformat(
                    width=width, height=height, format=encoder.pix_fmt
                )
                image.pts = self._tick
                image.time_base = encoder.time_base
                image.pict_type = av.video.frame.PictureType.NONE
                self._tick += 1
                result = encoder.encode(image)
                if len(result) == 1 and 0 < result[0].size <= MAX_PACKET:
                    self._due = now + self._interval
                    return bytes(result[0])
        except (av.FFmpegError, ValueError, OverflowError):
            self._encoder = None
        return None


class Pictures:
    """Readers only hold their current JPEG. They cannot stall or queue the producer."""

    def __init__(self, hub, fps: int):
        if type(fps) is not int or not 1 <= fps <= 15:
            raise PlaybackError("Invalid preview frame rate")
        self._hub = hub
        self._fps = fps
        self._lock = asyncio.Lock()
        self._readers = 0
        self._worker = None
        self._closed = False
        self._ready = asyncio.Event()
        self._latest = None
        self._revision = 0
        self._updated = 0.0

    def _notify(self, data=None):
        self._latest = data
        self._updated = time.monotonic()
        self._revision += 1
        self._ready.set()
        self._ready = asyncio.Event()

    async def _produce(self):
        encoder = JpegEncoder(self._fps)
        try:
            async with self._hub.subscribe() as frames:
                async for frame in frames:
                    if frame.codec not in VIDEO:
                        continue
                    generation = frames.generation
                    data = await asyncio.to_thread(encoder.push, frame, generation)
                    if data is not None and generation == frames.generation:
                        self._notify(data)
        except (av.FFmpegError, OSError, ValueError, RuntimeError, OverflowError):
            # A closed hub ends this response. Never log camera data or native errors.
            return
        finally:
            self._notify()

    async def _images(self):
        revision = -1
        while not self._closed and self._worker and not self._worker.done():
            if (
                self._latest is not None
                and revision != self._revision
                and time.monotonic() - self._updated < MAX_AGE
            ):
                revision = self._revision
                yield self._latest
            else:
                await self._ready.wait()

    @asynccontextmanager
    async def subscribe(self):
        async with self._lock:
            if self._closed or self._readers >= MAX_READERS:
                raise PlaybackError("Preview unavailable")
            if self._worker is None or self._worker.done():
                self._worker = asyncio.create_task(self._produce(), name="elma-preview")
            self._readers += 1
        reader = self._images()
        try:
            yield reader
        finally:
            await reader.aclose()
            async with self._lock:
                self._readers -= 1
                if not self._readers:
                    await self._stop()

    async def _stop(self):
        if self._worker:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
            self._worker = None
        self._notify()

    async def aclose(self):
        async with self._lock:
            self._closed = True
            await self._stop()
