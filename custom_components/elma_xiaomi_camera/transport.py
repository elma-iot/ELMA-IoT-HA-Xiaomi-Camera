"""Private MPEG-TS handoff for native Home Assistant HLS, without a subprocess."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from fractions import Fraction

import av

from .models import MODEL_029A02
from .pictures import MAX_PACKET, VIDEO, VideoDecoder, preview_size
from .playback import PlaybackError
from .wire.hub import random_access
from .wire.miss import Codec

CLOCK = Fraction(1, 1000)
CHUNK_SIZE = 188 * 128


class PacketSink:
    """An in-memory, non-seekable sink. Bound even a malformed muxer's output."""

    def __init__(self):
        self.data = bytearray()

    def write(self, data):
        if len(self.data) + len(data) > 2 * MAX_PACKET:
            raise PlaybackError("Transport limit exceeded")
        self.data.extend(data)
        return len(data)

    def take(self):
        if len(self.data) % 188:
            raise PlaybackError("Invalid transport framing")
        chunks = [
            bytes(self.data[start : start + CHUNK_SIZE])
            for start in range(0, len(self.data), CHUNK_SIZE)
        ]
        self.data.clear()
        return chunks


class VideoTransport:
    """Keep native access units unless HEVC needs an explicit AVC conversion."""

    def __init__(self, mode, fps, *, audio=False, model=None):
        if mode not in ("hevc", "h264") or type(fps) is not int or not 1 <= fps <= 15:
            raise PlaybackError("Invalid playback options")
        self._mode = mode
        self._fps = fps
        self._sink = PacketSink()
        self._container = self._track = None
        self._source = self._generation = None
        self._decoder = self._encoder = None
        self._audio = audio
        self._pcma = model == MODEL_029A02
        self._audio_decoder = self._resampler = self._aac = None
        self._next_sample = 0
        self._previous = None
        self._timestamp = 0
        self._due = 0

    def _mux(self, packet, codec):
        if self._container is None:
            self._container = av.open(
                self._sink,
                mode="w",
                format="mpegts",
                options={"flush_packets": "1", "max_interleave_delta": "100000"},
            )
            self._track = self._container.add_mux_stream(codec)
            if self._audio:
                self._aac = self._container.add_stream("aac", rate=48000)
                self._aac.layout = "mono"
                self._aac.bit_rate = 64000
                self._aac.codec_context.thread_count = 1
        packet.stream = self._track
        packet.time_base = CLOCK
        packet.dts = packet.pts = self._timestamp
        self._container.mux_one(packet)

    def _audio_samples(self, frame):
        """Accept only the measured mono 029a02 profile for G.711 A-law."""
        if self._pcma:
            # 640 single-byte samples in 40 ms, with a 16 kHz rate field.
            if (
                frame.codec != Codec.PCMA
                or len(frame.payload) != 640
                or frame.flags & 0x78 != 0x18
            ):
                return
        elif frame.codec != Codec.OPUS:
            return
        if self._audio_decoder is None:
            decoder = av.CodecContext.create("pcm_alaw" if self._pcma else "opus", "r")
            decoder.layout = "mono"
            decoder.sample_rate = 16000 if self._pcma else 48000
            decoder.thread_count = 1
            if self._pcma:
                self._resampler = av.AudioResampler(
                    format="fltp", layout="mono", rate=48000
                )
            self._audio_decoder = decoder
        for samples in self._audio_decoder.decode(av.Packet(frame.payload)):
            if self._resampler is not None:
                yield from self._resampler.resample(samples)
            else:
                yield samples

    def _monitor(self, frame, generation):
        """Map camera audio to Core-supported AAC on the video timeline."""
        if (
            self._aac is None
            or generation != self._generation
            or not 0 < len(frame.payload) <= 65536
            or abs(offset := frame.timestamp_ms - self._previous) > 1000
        ):
            return
        target = max(0, self._timestamp + offset) * 48
        if target + 4800 < self._next_sample:
            return
        with av.logging.Capture(local=True):
            try:
                for samples in self._audio_samples(frame):
                    if samples.sample_rate != 48000 or samples.samples > 5760:
                        continue
                    if self._next_sample == 0 or target > self._next_sample + 4800:
                        self._next_sample = target
                    samples.pts = self._next_sample
                    samples.time_base = Fraction(1, 48000)
                    self._next_sample += samples.samples
                    for packet in self._aac.encode(samples):
                        self._container.mux_one(packet)
            except (av.FFmpegError, ValueError, OverflowError):
                # A missing or malformed audio packet must not stop video.
                self._audio_decoder = self._resampler = None

    def _convert(self, frame):
        if self._decoder is None:
            self._decoder = VideoDecoder()
        images = self._decoder.decode(frame, self._generation)
        if not images or self._timestamp < self._due:
            return
        image = images[-1]
        width, height = preview_size(image)
        encoder = self._encoder
        if encoder is None or (encoder.width, encoder.height) != (width, height):
            encoder = av.CodecContext.create("libx264", "w")
            encoder.width, encoder.height = width, height
            encoder.pix_fmt = "yuv420p"
            encoder.time_base = CLOCK
            encoder.framerate = Fraction(self._fps, 1)
            encoder.thread_count = 1
            encoder.gop_size = 2 * self._fps
            encoder.options = {
                "tune": "zerolatency",
                "preset": "ultrafast",
                "crf": "24",
            }
            encoder.open()
            self._encoder = encoder
        image = image.reformat(width=width, height=height, format=encoder.pix_fmt)
        image.pts, image.time_base = self._timestamp, CLOCK
        image.pict_type = av.video.frame.PictureType.NONE
        for packet in encoder.encode(image):
            self._mux(packet, "h264")
        self._due = self._timestamp + round(1000 / self._fps)

    def push(self, frame, generation):
        if frame.codec in (Codec.OPUS, Codec.PCMA):
            self._monitor(frame, generation)
            return self._sink.take()
        codec = VIDEO.get(frame.codec)
        if not codec or not 0 < len(frame.payload) <= MAX_PACKET:
            return []
        if self._source is not None and self._source != codec:
            raise PlaybackError("Source codec changed")
        key = random_access(frame)
        if generation != self._generation:
            if not key:
                return []
            self._generation = generation
            self._source = codec
            self._decoder = self._encoder = None
            self._audio_decoder = self._resampler = None
            self._due = 0
        if self._previous is not None:
            delta = frame.timestamp_ms - self._previous
            self._timestamp += delta if 0 < delta <= 2000 else 50
        self._previous = frame.timestamp_ms
        with av.logging.Capture(local=True):
            if codec == "hevc" and self._mode == "h264":
                self._convert(frame)
            else:
                packet = av.Packet(frame.payload)
                packet.is_keyframe = key
                self._mux(packet, codec)
        return self._sink.take()

    def close(self):
        if self._container is not None:
            with av.logging.Capture(local=True):
                self._container.close()
            self._container = self._track = None
        self._sink.data.clear()
        self._decoder = self._encoder = None
        self._audio_decoder = self._resampler = self._aac = None


def transport_source(hub, mode, fps):
    """Open exactly one reader for the private HA stream worker."""

    @asynccontextmanager
    async def source():
        audio = getattr(hub, "audio", False) is True
        muxer = VideoTransport(
            mode, fps, audio=audio, model=getattr(hub, "model", None)
        )

        async def chunks():
            async with hub.subscribe() as frames:
                async for frame in frames:
                    if frame.codec not in VIDEO and not (
                        audio and frame.codec in (Codec.OPUS, Codec.PCMA)
                    ):
                        continue
                    # Never close the container while PyAV is inside mux_one.
                    job = asyncio.create_task(
                        asyncio.to_thread(muxer.push, frame, frames.generation)
                    )
                    try:
                        result = await asyncio.shield(job)
                    except asyncio.CancelledError:
                        await asyncio.gather(job, return_exceptions=True)
                        raise
                    for chunk in result:
                        yield chunk

        iterator = chunks()
        try:
            yield iterator
        except (av.FFmpegError, RuntimeError, ValueError, OverflowError):
            # EOF prompts Core to reconnect. Don't expose native or media error text.
            return
        finally:
            await iterator.aclose()
            await asyncio.to_thread(muxer.close)

    return source
