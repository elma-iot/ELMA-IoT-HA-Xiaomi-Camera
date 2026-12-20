"""One ephemeral, full-size calibration photo. No recording or file output."""

from __future__ import annotations

import asyncio
import base64
import time
import warnings
from io import BytesIO

import av

from .pictures import VIDEO, VideoDecoder

_MAX_BYTES = 1_800_000
_MAX_CHARS = 4 * ((_MAX_BYTES + 2) // 3)
_TIMEOUT = 15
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
    with av.logging.Capture(local=True):
        # Calibration and the arrival worker must see identical luma conversion.
        gray = image.to_ndarray(format="gray")
        with image.to_image() as color:
            return gray, _preview(color)


async def async_capture(hass, cam):
    """Borrow a silent monitor reader, returning only its first decoded still."""
    try:
        hub = cam.hub
        epoch = hub.control_epoch
        if epoch % 2:
            raise ValueError(_UNAVAILABLE)
        decoder = VideoDecoder()
        async with asyncio.timeout(_TIMEOUT), hub.subscribe(monitor=True) as frames:
            # A monitor starts on a keyframe. Bound malformed or delayed GOPs.
            for _ in range(24):
                arrived, frame = await anext(frames)
                if frame.codec not in VIDEO:
                    continue
                generation = frames.generation
                result = await hass.async_add_executor_job(
                    _decode, decoder, frame, generation
                )
                if (
                    epoch != hub.control_epoch
                    or generation != frames.generation
                    or time.monotonic() - arrived > 2
                ):
                    break
                if result is not None:
                    return result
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
