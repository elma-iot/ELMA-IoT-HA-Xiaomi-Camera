"""Explicit, single-owner push-to-talk over an existing authenticated view."""

from __future__ import annotations

import asyncio
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from fractions import Fraction

from .cs2 import CS2Connection, CS2Error
from .miss import Codec, MissStream
from .session import SessionError

# The return audio codec is not a speaker capability advertisement.
_C300 = "xiaomi.camera.c01a01"
_MI360 = "chuangmi.camera.029a02"
_CW700S = "isa.camera.700sa"
_LINKS = {_C300: "tcp", _MI360: "udp", _CW700S: "tcp"}
TALK_MODELS = tuple(_LINKS)
PCM_BYTES = 1280  # 40 ms of 16 kHz mono signed little-endian 16-bit PCM
_START = b"\x00\x00\x01\x06"
_STOP = b"\x00\x00\x01\x08"
_LIMIT = 30.0
_WARMUP = 1.0
_WRITE_TIMEOUT = 0.2
_BUSY: set[MissStream] = set()


class TalkError(RuntimeError):
    """Fixed labels only. Never let exceptions from media libraries reach HA."""

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def _check_view(stream: MissStream) -> None:
    """Reject a known conflict with the provisional CW700S TCP/Opus profile."""
    if (
        not stream._active
        or not stream._link._viewing
        or stream._link._stage is not None
    ):
        raise TalkError("unavailable")
    # Silent previews normally have no inbound audio. Do not start monitoring
    # to probe a speaker, infer support from a codec, or try a fallback codec.
    if stream._model == _CW700S and not stream._audio_codecs.issubset((Codec.OPUS,)):
        raise TalkError("unavailable")


class _Opus:
    """One libopus encoder per press. Used exclusively in the executor."""

    def __init__(self):
        import av

        if sys.byteorder != "little":
            raise TalkError("encoder")
        self._av = av
        with av.logging.Capture(local=True):
            codec = av.CodecContext.create("libopus", "w")
            codec.layout = "mono"
            codec.format = "s16"
            codec.sample_rate = 16000
            codec.time_base = Fraction(1, 16000)
            codec.bit_rate = 24000
            codec.thread_count = 1
            codec.options = {"application": "voip", "frame_duration": "20"}
            codec.open()
            if codec.options or codec.frame_size != 320:
                raise TalkError("encoder")
        self._codec = codec
        self._samples = 0

    def encode(self, pcm: bytes) -> list[bytes]:
        av = self._av
        packets = []
        with av.logging.Capture(local=True):
            for offset in (0, 640):
                frame = av.AudioFrame(format="s16", layout="mono", samples=320)
                frame.sample_rate = 16000
                frame.time_base = self._codec.time_base
                frame.pts = self._samples
                frame.planes[0].update(pcm[offset : offset + 640])
                self._samples += 320
                part = self._codec.encode(frame)
                if len(part) != 1 or not 0 < part[0].size <= 512:
                    raise TalkError("encoder")
                packets.append(bytes(part[0]))
        return packets


class _Alaw:
    """Mi 360 speaker. Encode each 40 ms block at the camera's 16 kHz rate."""

    def __init__(self):
        import av

        if sys.byteorder != "little":
            raise TalkError("encoder")
        self._av = av
        with av.logging.Capture(local=True):
            codec = av.CodecContext.create("pcm_alaw", "w")
            codec.layout = "mono"
            codec.format = "s16"
            codec.sample_rate = 16000
            codec.thread_count = 1
            codec.open()
            self._codec = codec

    def encode(self, pcm: bytes) -> list[bytes]:
        if type(pcm) is not bytes or len(pcm) != PCM_BYTES:
            raise TalkError("input")
        with self._av.logging.Capture(local=True):
            frame = self._av.AudioFrame(format="s16", layout="mono", samples=640)
            frame.sample_rate = 16000
            frame.planes[0].update(pcm)
            (packet,) = self._codec.encode(frame)
        if packet.size != 640:
            raise TalkError("encoder")
        return [bytes(packet)]


async def _run_encoder(fn, *args):
    try:
        async with asyncio.timeout(0.5):
            return await asyncio.to_thread(fn, *args)
    except Exception:  # noqa: BLE001 - discard library error details and input
        failure = TalkError("encoder")
    raise failure


async def _speaker(stream: MissStream, enable: bool) -> None:
    try:
        async with asyncio.timeout(1):
            value = stream._session.encode(_START if enable else _STOP)
            await stream._link.command(0x1001, value)
            return
    except (SessionError, CS2Error, OSError):
        pass
    raise TalkError("start" if enable else "stop")


async def _stop(stream: MissStream) -> None:
    """Complete the bounded stop on this same link, including on cancellation."""
    job = asyncio.create_task(_speaker(stream, False))
    cancelled = None
    while not job.done():
        try:
            await asyncio.shield(job)
        except asyncio.CancelledError as exc:
            cancelled = exc
        except TalkError:
            break
    if cancelled is not None:
        if not job.cancelled():
            job.exception()
        raise cancelled
    job.result()


class _Channel:
    """Do not queue, retry, share an encoder, or transfer audio to another session."""

    def __init__(self, stream: MissStream, encoder: _Opus | _Alaw):
        self._stream = stream
        self._encoder = encoder
        self._owner = asyncio.current_task()
        self._due = 0.0
        self._pcma = stream._model == _MI360

    async def send(self, pcm: bytes) -> None:
        if self._owner is None or asyncio.current_task() is not self._owner:
            raise TalkError("unavailable")
        if type(pcm) is not bytes or len(pcm) != PCM_BYTES:
            raise TalkError("input")
        stream = self._stream
        _check_view(stream)
        now = asyncio.get_running_loop().time
        started = now()
        packets = await _run_encoder(self._encoder.encode, pcm)
        period = 0.04 if self._pcma else 0.02
        send = (
            stream._link._send_speaker_pcma
            if self._pcma
            else stream._link._send_speaker_opus
        )
        for payload in packets:
            delay = self._due - now()
            if delay > 0:
                await asyncio.sleep(delay)
            _check_view(stream)
            if now() - started > 0.15:
                raise TalkError("stale")
            # Allow small timer jitter without building a catch-up burst.
            self._due = max(self._due + period, now() + period - 0.002)
            try:
                protected = stream._session.encode(payload)
                async with asyncio.timeout(_WRITE_TIMEOUT):
                    await send(protected, time.time_ns() // 1_000_000)
                continue
            except (SessionError, CS2Error, OSError):
                pass
            raise TalkError("send")

    def close(self) -> None:
        self._owner = self._stream = self._encoder = None


@asynccontextmanager
async def open_talk(stream: MissStream, model: str) -> AsyncIterator[_Channel]:
    """One explicit press. The caller owns the input device and release signal."""
    if (
        type(model) is not str
        or model not in TALK_MODELS
        or type(stream) is not MissStream
        or type(stream._model) is not str
        or stream._model != model
        or type(stream._link) is not CS2Connection
        or stream.mode != _LINKS[model]
        or stream._link.mode != stream.mode
    ):
        raise TalkError("unavailable")
    _check_view(stream)
    if stream in _BUSY:
        raise TalkError("busy")
    _BUSY.add(stream)
    try:
        encoder = await _run_encoder(_Alaw if model == _MI360 else _Opus)
        _check_view(stream)
        if (
            not stream._session._active
            or stream._session._deadline - time.monotonic() < _LIMIT + 2
        ):
            raise TalkError("unavailable")
        channel = _Channel(stream, encoder)
        deadline = asyncio.timeout(_LIMIT)
        completed = False
        try:
            async with deadline:
                await _speaker(stream, True)
                await asyncio.sleep(_WARMUP)
                _check_view(stream)
                yield channel
                completed = True
        except TimeoutError:
            if not deadline.expired():
                raise
            raise TalkError("limit") from None
        finally:
            channel.close()
            try:
                await _stop(stream)
            except TalkError:
                if completed:
                    raise
    finally:
        _BUSY.discard(stream)
