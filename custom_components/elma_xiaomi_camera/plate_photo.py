"""Ephemeral native calibration frames. No recording or file output."""

from __future__ import annotations

import asyncio
import base64
import time
import warnings
from contextvars import Context
from io import BytesIO

import av

from .pictures import VIDEO, VideoDecoder
from .plate_text import EnrollmentIssue
from .wire.hub import random_access

_MAX_BYTES = 1_800_000
_MAX_CHARS = 4 * ((_MAX_BYTES + 2) // 3)
_TIMEOUT = 15
_ATTEMPTS = 3
_DECODE_LIMIT = 8
_FRESH = 2
_LIVE_IDLE = 4
_LIVE_INTERVAL = 1 / 3
_UNAVAILABLE = "Calibration image unavailable"
_INVALID = "Invalid calibration image"


def _check_size(width, height):
    if not 1 <= width <= 4096 or not 1 <= height <= 2304:
        raise ValueError(_INVALID)


def _preview(image):
    """Write fresh pixels only. Preserve resolution even for large images."""
    image.info.clear()
    for quality in (86, 60, 36, 16):
        with BytesIO() as output:
            image.save(output, "JPEG", quality=quality, exif=b"", icc_profile=None)
            if 0 < output.tell() <= _MAX_BYTES:
                return base64.b64encode(output.getbuffer()).decode("ascii")
    raise ValueError(_INVALID)


def _decode(decoder, frame, generation):
    images = decoder.decode(frame, generation)
    if not images:
        return None
    image = images[-1]
    _check_size(image.width, image.height)
    return image


def _convert(image):
    with av.logging.Capture(local=True):
        # Calibration and the arrival worker must see identical luma conversion.
        gray = image.to_ndarray(format="gray")
        with image.to_image() as color:
            return gray, _preview(color)


def _live_result(image, box):
    """The display, plate outline and calibration still all use the same frame."""
    from . import plate_vision

    gray, jpeg = _convert(image)
    try:
        plate, corners = plate_vision.read_plate(gray, box)
    except Exception:  # noqa: BLE001 - optional recognition must not leak details
        plate, corners = None, None
    return gray, jpeg, plate, corners


class LivePreview:
    """One draft's silent reader, latest decoded frame and on-demand analysis."""

    def __init__(self, hass, cam):
        self._hass = hass
        self._hub = cam.hub
        self._epoch = self._hub.control_epoch
        self._worker = self._timer = self._latest = self._frames = None
        self._closed = self._busy = False
        self._due = 0.0
        self._ready = asyncio.Event()

    @property
    def closed(self):
        return self._closed

    def valid_source(self, source):
        return (
            not self._closed
            and self._hub.streaming
            and self._epoch == self._hub.control_epoch
            and self._frames is not None
            and source == (self._hub.generation, self._frames.generation)
        )

    def idle_after_sample(self):
        """Re-arm expiry after a multi-frame enrollment on a panel reader."""
        if not self._closed and not self._timer:
            self._timer = asyncio.get_running_loop().call_later(
                _LIVE_IDLE, self.close, context=Context()
            )

    def close(self):
        """Invalidate a pending result immediately, even if it is in the executor."""
        if self._closed:
            return
        self._closed = True
        self._latest = self._frames = None
        self._ready.set()
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self._worker and self._worker is not asyncio.current_task(
            loop=self._worker.get_loop()
        ):
            self._worker.cancel()

    async def wait_closed(self):
        """Wait for the hub context manager to release this reader."""
        if self._worker:
            await asyncio.shield(asyncio.gather(self._worker, return_exceptions=True))

    def _current(self, arrived, source):
        if self._epoch != self._hub.control_epoch:
            raise ValueError(_UNAVAILABLE)
        return (
            not self._closed
            and self._hub.streaming
            and source == self._hub.generation
            and time.monotonic() - arrived <= _FRESH
        )

    async def _run(self):
        """Decode interdependent frames in order. Never queue work for OCR."""
        try:
            decoder = VideoDecoder()
            async with self._hub.subscribe(monitor=True) as frames:
                self._frames = frames
                async for arrived, frame in frames:
                    if self._closed or self._epoch != self._hub.control_epoch:
                        break
                    if frame.codec not in VIDEO:
                        continue
                    if time.monotonic() - arrived > _FRESH:
                        frames.reset()
                        continue
                    generation = frames.generation
                    source = self._hub.generation
                    image = await self._hass.async_add_executor_job(
                        _decode, decoder, frame, generation
                    )
                    if (
                        image is not None
                        and generation == frames.generation
                        and self._current(arrived, source)
                    ):
                        self._latest = (
                            arrived,
                            source,
                            generation,
                            frame.timestamp_ms,
                            image,
                        )
                        self._ready.set()
        except Exception:  # noqa: BLE001 - no native or camera errors in task logs
            return
        finally:
            self.close()

    async def next_frame(self, box):
        """Display the preview with a result computed from that same image."""
        return (
            await self.next_sample(
                box, _live_result, _LIVE_INTERVAL, allow_backlog=True
            )
        )[-1]

    async def async_reference(self, box, plate):
        """Enroll only from a fresh, native color image of this camera."""

        def reference(image, region):
            from .plate_vehicle import enroll

            try:
                return enroll(image, region, plate)
            except EnrollmentIssue as exc:
                return exc.reason
            except ValueError:
                # A miss must not close the live preview or leak detector details.
                return None

        misses = set()
        for _ in range(3):
            result = (await self.next_sample(box, reference, _LIVE_INTERVAL))[-1]
            if type(result) is not str:
                break
            misses.add(result)
        if type(result) is str:
            # Prefer the furthest verified stage over a later transient miss.
            for reason in ("color", "car", "mismatch", "plate"):
                if reason in misses:
                    raise EnrollmentIssue(reason)
            raise ValueError(_UNAVAILABLE)
        if result is None:
            raise ValueError(_UNAVAILABLE)
        return result

    async def next_sample(
        self, box, process, interval, *, allow_backlog=False, background=False
    ):
        """Run one bounded operation on the latest native frame, outside HA's loop."""
        if self._busy or self._closed:
            raise ValueError(_UNAVAILABLE)
        self._busy = True
        if self._timer:
            self._timer.cancel()
            self._timer = None
        loop = asyncio.get_running_loop()
        try:
            if self._epoch % 2 or self._epoch != self._hub.control_epoch:
                raise ValueError(_UNAVAILABLE)
            if self._worker is None:
                self._worker = asyncio.create_task(
                    self._run(), name="elma-calibration-preview", context=Context()
                )
            # A persistent subscriber must leave reconnect and authentication
            # backoff to the hub, even when a camera is offline for minutes.
            async with asyncio.timeout(None if background else _TIMEOUT):
                while not self._closed:
                    if (delay := self._due - loop.time()) > 0:
                        await asyncio.sleep(delay)
                    await self._ready.wait()
                    if self._closed:
                        break
                    self._ready.clear()
                    arrived, source, generation, stamp, image = self._latest
                    self._latest = None
                    if not self._current(arrived, source):
                        continue
                    self._due = loop.time() + interval
                    result = await self._hass.async_add_executor_job(
                        Context().run, process, image, box
                    )
                    if self._current(arrived, source) and (
                        allow_backlog or generation == self._frames.generation
                    ):
                        if not background:
                            self._timer = loop.call_later(
                                _LIVE_IDLE, self.close, context=Context()
                            )
                        return arrived, (source, generation), stamp, result
                    del result, image
        except asyncio.CancelledError:
            self.close()
            raise
        except Exception:  # noqa: BLE001 - sanitize conversion and timeout errors
            self.close()
            raise ValueError(_UNAVAILABLE) from None
        finally:
            self._busy = False
        raise ValueError(_UNAVAILABLE)


async def async_capture(hass, cam, check=None):
    """Try up to three fresh keyframes within one silent subscription and deadline."""
    try:
        hub = cam.hub
        epoch = hub.control_epoch
        if epoch % 2:
            raise ValueError(_UNAVAILABLE)
        attempts = remaining = 0
        decoder = None
        async with asyncio.timeout(_TIMEOUT), hub.subscribe(monitor=True) as frames:
            # A damaged keyframe can leave dozens of unusable delta frames.
            # Skip those without opening another session or flooding the executor.
            for _ in range(_ATTEMPTS * 128):
                arrived, frame = await anext(frames)
                if epoch != hub.control_epoch or frames.closed:
                    break
                if frame.codec not in VIDEO:
                    continue
                if random_access(frame):
                    if attempts >= _ATTEMPTS:
                        break
                    if check is not None:
                        check()
                    attempts += 1
                    remaining = _DECODE_LIMIT
                    decoder = VideoDecoder()
                if time.monotonic() - arrived > _FRESH:
                    remaining = 0
                if not remaining:
                    continue
                remaining -= 1
                generation = frames.generation
                source = hub.generation
                image = await hass.async_add_executor_job(
                    _decode, decoder, frame, generation
                )
                if epoch != hub.control_epoch or frames.closed:
                    break
                if (
                    generation != frames.generation
                    or time.monotonic() - arrived > _FRESH
                ):
                    remaining = 0
                    continue
                if image is None:
                    continue
                # This frame is self-contained. A backlog of newer packets during
                # JPEG conversion cannot invalidate it, but a source restart can.
                try:
                    result = await hass.async_add_executor_job(_convert, image)
                except (ValueError, OSError, av.FFmpegError):
                    remaining = 0
                    continue
                if epoch != hub.control_epoch or frames.closed:
                    break
                if (
                    source == hub.generation
                    and hub.streaming
                    and time.monotonic() - arrived <= _FRESH
                ):
                    return result
                remaining = 0
                del result, image
    except Exception:  # noqa: BLE001 - hide native errors, never catch cancellation
        raise ValueError(_UNAVAILABLE) from None
    raise ValueError(_UNAVAILABLE)


def _upload(encoded):
    import numpy as np
    from PIL import Image

    raw = base64.b64decode(encoded, validate=True)
    if (
        len(raw) > _MAX_BYTES
        or not raw.startswith(b"\xff\xd8\xff")
        or not raw.endswith(b"\xff\xd9")
        or base64.b64encode(raw).decode("ascii") != encoded
    ):
        raise ValueError(_INVALID)
    with warnings.catch_warnings():
        # Catch malformed image warnings without promoting unrelated HA warnings.
        warnings.filterwarnings("error", module=r"^PIL\.")
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with BytesIO(raw) as data, Image.open(data, formats=("JPEG",)) as source:
            _check_size(*source.size)
            # Pillow is now at the first scan, past any embedded EXIF thumbnail.
            # Reject concatenated images and trailing data as well as non-JPEG.
            if (
                source.format != "JPEG"
                or raw.find(b"\xff\xd9", data.tell()) != len(raw) - 2
            ):
                raise ValueError(_INVALID)
            source.load()
            with source.convert("RGB") as color:
                gray = np.asarray(color.convert("L"))
                return gray, _preview(color)


async def async_upload(hass, encoded):
    """Decode one bounded, canonical base64 JPEG without consulting any URI."""
    if (
        type(encoded) is not str
        or not 0 < len(encoded) <= _MAX_CHARS
        or len(encoded) % 4
        or not encoded.isascii()
    ):
        raise ValueError(_INVALID)
    try:
        return await hass.async_add_executor_job(_upload, encoded)
    except Exception:  # noqa: BLE001 - hide arbitrary uploader and decoder errors
        raise ValueError(_INVALID) from None
