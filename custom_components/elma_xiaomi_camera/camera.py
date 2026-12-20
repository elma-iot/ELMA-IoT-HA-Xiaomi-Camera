"""On-demand live views through Home Assistant's own protected camera routes."""

import asyncio
import math
import re
from dataclasses import replace

from aiohttp import web
from homeassistant.components.camera import (
    Camera,
    CameraEntityFeature,
    StreamType,
    get_dynamic_camera_stream_settings,
)
from homeassistant.components.stream import Stream, create_stream
from homeassistant.components.stream.const import ATTR_STREAMS
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DEFAULT_FPS, DEFAULT_PLAYBACK, DOMAIN
from .entity import camera_device
from .models import MODEL_700SA
from .overlay_entities import OverlayEntities
from .pictures import Pictures
from .playback import PlaybackError, PrivatePlayback
from .transport import transport_source

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    """Only owner-enrolled cameras have a media source."""
    if "account" not in entry.data:
        return
    fps = entry.options.get("fps", DEFAULT_FPS)
    mode = entry.options.get("playback", DEFAULT_PLAYBACK)
    entities = []
    for binding in entry.runtime_data.cameras:
        if binding.hub is None:
            continue
        if mode in ("h264", "hevc"):
            bridge = PrivatePlayback(transport_source(binding.hub, mode, fps))
            entities.append(ElmaCamera(binding.identity, bridge, binding, fps))
        else:
            entities.append(PreviewCamera(binding.identity, binding, fps))
    if entities:
        async_add_entities(entities)


class PreviewCamera(Camera):
    """Serve a single shared JPEG preview, without advertising a stream URL."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, identity, binding, fps):
        if not isinstance(identity, str) or not re.fullmatch("[a-f0-9]{64}", identity):
            raise PlaybackError("Invalid camera identity")
        super().__init__()
        self._attr_unique_id = f"{identity}_primary"
        self._binding = binding
        self._overlay = None
        self._audio_enabled = False
        self._attr_device_info = (
            camera_device(binding)
            if binding
            else DeviceInfo(identifiers={(DOMAIN, identity)})
        )
        self._coordinator = binding.coordinator if binding else None
        self._pictures = Pictures(binding.hub, fps) if binding else None
        self._set_viewing = (
            getattr(binding.hub, "set_viewing", None) if binding else None
        )
        self._attr_frame_interval = 1 / fps
        self._viewers = 0
        self._unloaded = False

    @property
    def extra_state_attributes(self):
        if self._binding is None or self._unloaded:
            return None
        attrs = {
            "elma_overlay": True,
            "elma_controls": self._overlay.controls if self._overlay else {},
        }
        if getattr(getattr(self._binding, "peer", None), "model", None) == MODEL_700SA:
            attrs["elma_telephoto"] = 2.8
        if self._audio_enabled:
            attrs["elma_audio"] = True
        if getattr(self._binding, "speaker", None) is not None:
            attrs["elma_push_to_talk"] = True
            attrs["elma_talk_ws"] = True
        return attrs

    @property
    def is_streaming(self):
        return self._viewers > 0 and not self._unloaded

    def _live(self, change):
        previous = self.is_streaming
        self._viewers += change
        if self._set_viewing:
            self._set_viewing(self.is_streaming)
        if self.is_streaming != previous and self.hass is not None:
            self.async_write_ha_state()

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        if (
            self._binding is not None
            and self.registry_entry
            and self.platform.config_entry
        ):
            self._overlay = OverlayEntities(self, self._binding)
        if self._coordinator:
            self.async_on_remove(
                self._coordinator.async_add_listener(self.async_write_ha_state)
            )

    @callback
    def async_entity_id_changed(self, old_entity_id):
        """Core moved the camera in place. Keep the current view and listeners."""
        super().async_entity_id_changed(old_entity_id)
        if self._overlay:
            self._overlay.refresh()

    @property
    def available(self):
        if self._unloaded or self._coordinator and self._coordinator.data is None:
            return False
        return super().available

    async def async_camera_image(self, width=None, height=None):
        if self._unloaded or self._pictures is None:
            return None
        try:
            async with asyncio.timeout(9), self._pictures.subscribe() as images:
                return await anext(images, None)
        except (TimeoutError, PlaybackError):
            return None

    async def handle_async_still_stream(self, request, interval):
        """Keep one subscription per HA request. Each slow peer skips stale JPEGs."""
        if self._unloaded or self._pictures is None:
            raise web.HTTPServiceUnavailable
        if not math.isfinite(interval) or interval < 0:
            raise web.HTTPBadRequest
        response = web.StreamResponse(
            headers={
                "Content-Type": "multipart/x-mixed-replace; boundary=elma",
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            }
        )
        started = False
        try:
            async with self._pictures.subscribe() as images:
                while not self._unloaded:
                    async with asyncio.timeout(55 if started else 25):
                        image = await anext(images, None)
                    if image is None:
                        break
                    part = (
                        b"--elma\r\nContent-Type: image/jpeg\r\nContent-Length: "
                        + str(len(image)).encode("ascii")
                        + b"\r\n\r\n"
                        + image
                        + b"\r\n"
                    )
                    async with asyncio.timeout(5):
                        if not started:
                            await response.prepare(request)
                            started = True
                            self._live(1)
                            # Chrome displays a multipart image when the next part arrives.
                            await response.write(part)
                        await response.write(part)
                    if interval > self.frame_interval:
                        await asyncio.sleep(min(interval, 30))
        except (TimeoutError, ConnectionError, PlaybackError):
            pass
        finally:
            if started:
                self._live(-1)
        if not started:
            raise web.HTTPServiceUnavailable
        return response

    async def async_will_remove_from_hass(self):
        self._unloaded = True
        if self._set_viewing:
            self._set_viewing(False)
        if self._pictures:
            await self._pictures.aclose()
        await super().async_will_remove_from_hass()


class ElmaCamera(PreviewCamera):
    """Optional local HLS. Never expose a raw source to WebRTC providers."""

    _attr_supported_features = CameraEntityFeature.STREAM
    # HLS teardown below must also be skipped on an in-place registry rename.
    async_entity_id_changed = PreviewCamera.async_entity_id_changed

    def __init__(
        self, identity: str, playback: PrivatePlayback, binding=None, fps=DEFAULT_FPS
    ) -> None:
        if type(playback) is not PrivatePlayback:
            raise PlaybackError("Invalid private source")
        self._uri = playback.uri if binding is None else None
        super().__init__(identity, binding, fps)
        self._playback = playback
        if binding is not None:
            self._audio_enabled = getattr(binding.hub, "audio", False) is True
            self._playback.activity = self._live
        self._lock = asyncio.Lock()

    @property
    def use_stream_for_stills(self) -> bool:
        return True

    def _check_route(self) -> None:
        if (
            self._unloaded
            or self.webrtc_provider is not None
            or self.camera_capabilities.frontend_stream_types != {StreamType.HLS}
            or self._uri is not None
            and self._playback.uri != self._uri
        ):
            raise PlaybackError("Private playback unavailable")

    async def async_create_stream(self) -> Stream:
        """Keep Camera.stream_source() empty even when a stream is active."""
        async with self._lock:
            self._check_route()
            if self.stream is None:
                if self._uri is None:
                    await self._playback.open()
                    self._uri = self._playback.uri
                settings = await get_dynamic_camera_stream_settings(
                    self.hass, self.entity_id
                )
                self._check_route()
                self.stream = create_stream(
                    self.hass,
                    self._uri,
                    options={},
                    dynamic_stream_settings=settings,
                    stream_label=self.entity_id,
                )
                self.stream.set_update_callback(self.async_write_ha_state)
            return self.stream

    async def async_will_remove_from_hass(self) -> None:
        async with self._lock:
            self._unloaded = True
            try:
                await self._playback.aclose()
            finally:
                if self.stream:
                    # Stop preloaded workers without editing HA's stored preferences.
                    self.stream.dynamic_stream_settings = replace(
                        self.stream.dynamic_stream_settings, preload_stream=False
                    )
                    await self.stream.stop()
                    # Core retains registered streams for lookup even after stop().
                    streams = self.hass.data["stream"][ATTR_STREAMS]
                    if self.stream in streams:
                        streams.remove(self.stream)
                    self.stream = None
        await super().async_will_remove_from_hass()
