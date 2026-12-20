"""Temporary, authenticated speaker lease. No HA events, storage or public URLs."""

import asyncio
import re
import time

from aiohttp import web
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components.http import (
    KEY_HASS,
    KEY_HASS_REFRESH_TOKEN_ID,
    KEY_HASS_USER,
    HomeAssistantView,
    require_admin,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .experiments import talk_enabled
from .wire.talk import PCM_BYTES, TALK_MODELS, open_talk

_REGISTERED = f"{DOMAIN}_intercom_view"
_LIMIT = 15.0
_IDLE = 0.8
_MAX_AGE = 0.20
_POST_PERIOD = 0.04
_PCM_LENGTHS = (2 * PCM_BYTES, 4 * PCM_BYTES)  # 80 ms or a 160 ms catch-up pair


class Speaker:
    """Own an encoder and stop it when the last viewer leaves or the user releases."""

    def __init__(self, cam):
        self.cam = cam
        self._task = None
        self._owner = None
        self._queue = None
        self._seq = 0
        self._last_received = self._next_upload = 0.0
        self._ready = False

    async def _speak(self, started):
        try:
            async with (
                asyncio.timeout(_LIMIT),
                self.cam.hub.control(speaker=True) as stream,
                open_talk(stream, self.cam.peer.model) as channel,
            ):
                self._last_received = time.monotonic()
                self._ready = True
                started.set()
                while True:
                    remaining = self._last_received + _IDLE - time.monotonic()
                    if remaining <= 0:
                        break
                    async with asyncio.timeout(remaining):
                        received, pcm = await self._queue.get()
                    if self.cam.hub.control_session() is not stream:
                        break
                    if time.monotonic() - received > _MAX_AGE:
                        del pcm
                        continue
                    await channel.send(pcm)
                    del pcm
        except Exception:  # noqa: BLE001 - never log user data or encoder errors
            self._ready = False
        finally:
            self._ready = False
            self._queue = None
            self._owner = None
            started.set()

    async def start(self, owner):
        if self._task and not self._task.done():
            raise web.HTTPConflict
        self._owner = owner
        self._queue = asyncio.Queue(maxsize=4)
        self._seq = 0
        self._next_upload = 0.0
        started = asyncio.Event()
        task = self._task = asyncio.create_task(
            self._speak(started), name="ELMA speaker"
        )
        # A release can cancel the worker before its first instruction.
        task.add_done_callback(lambda _: started.set())
        try:
            async with asyncio.timeout(4):
                await started.wait()
        except (asyncio.CancelledError, TimeoutError):
            if self._task is task:
                await self.close()
            raise
        if self._task is not task or not self._ready or self._owner != owner:
            raise web.HTTPConflict

    def check_owner(self, owner):
        if (
            self._owner is None
            or self._owner != owner
            or not self._task
            or self._task.done()
        ):
            raise web.HTTPConflict

    async def submit(self, owner, sequence, body):
        self.check_owner(owner)
        now = time.monotonic()
        if (
            not self._ready
            or type(sequence) is not int
            or sequence != self._seq
            or type(body) is not bytes
            or len(body) not in _PCM_LENGTHS
            or now - self._last_received > _IDLE
            # Permit a pair of sequential uploads to arrive together after
            # network jitter, but never accept a sustained burst.
            or self._next_upload > now + _POST_PERIOD
        ):
            await self.close()
            raise web.HTTPConflict
        self._last_received = now
        self._next_upload = max(now, self._next_upload) + _POST_PERIOD
        self._seq += 1
        # At most four unsent 40 ms blocks. Drop the oldest under pressure
        # instead of stretching the timeline or replaying stale speech.
        for offset in range(0, len(body), PCM_BYTES):
            if self._queue.full():
                self._queue.get_nowait()
            self._queue.put_nowait((now, body[offset : offset + PCM_BYTES]))

    async def close(self):
        self._ready = False
        task = self._task
        if task and not task.done():
            if not task.cancelling():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if self._task is task:
            self._queue = self._owner = None


def _resolve(hass, entity_id):
    record = er.async_get(hass).async_get(entity_id)
    if (
        not record
        or record.disabled_by
        or record.platform != DOMAIN
        or not record.config_entry_id
    ):
        raise web.HTTPNotFound
    entry = hass.config_entries.async_get_entry(record.config_entry_id)
    if not entry or entry.domain != DOMAIN or entry.state != ConfigEntryState.LOADED:
        raise web.HTTPNotFound
    for cam in getattr(entry.runtime_data, "cameras", ()):
        if (
            record.unique_id == cam.identity + "_primary"
            and cam.speaker is not None
            and talk_enabled(entry, cam)
            and cam.peer.model in TALK_MODELS
        ):
            return cam.speaker
    raise web.HTTPNotFound


class TalkView(HomeAssistantView):
    """Use only authenticated, admin-initiated HTTPS POSTs on HA's own port."""

    url = "/api/elma_xiaomi_camera/talk/{entity_id}/{operation}"
    name = "api:elma_xiaomi_camera:talk"
    requires_auth = True
    max_body_size = max(_PCM_LENGTHS) + 1

    @require_admin
    async def post(self, request, entity_id, operation):
        user = request[KEY_HASS_USER]
        auth_id = request.get(KEY_HASS_REFRESH_TOKEN_ID)
        if (
            not request.secure
            or not auth_id
            or request.query
            or not request.headers.get("Authorization", "").startswith("Bearer ")
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or not re.fullmatch(r"camera[.][a-z0-9_]{1,128}", entity_id)
            or not user.permissions.check_entity(entity_id, POLICY_CONTROL)
        ):
            raise web.HTTPForbidden
        lease = request.headers.get("X-ELMA-Lease", "")
        if (
            operation not in ("start", "pcm", "stop")
            or not re.fullmatch("[0-9a-f]{32}", lease)
            or request.content_type != "application/octet-stream"
            or "Content-Encoding" in request.headers
            or request.content_length
            not in (_PCM_LENGTHS if operation == "pcm" else (0, None))
            or "Transfer-Encoding" in request.headers
        ):
            raise web.HTTPBadRequest
        speaker = _resolve(request.app[KEY_HASS], entity_id)
        owner = (user.id, auth_id, lease)
        try:
            if operation == "start":
                await speaker.start(owner)
            elif operation == "stop":
                speaker.check_owner(owner)
                await speaker.close()
            else:
                speaker.check_owner(owner)
                seq = request.headers.get("X-ELMA-Sequence", "")
                if not re.fullmatch(r"[0-9]{1,3}", seq):
                    raise web.HTTPBadRequest
                async with asyncio.timeout(0.4):
                    data = await request.read()
                if len(data) != request.content_length:
                    raise web.HTTPBadRequest
                if _resolve(request.app[KEY_HASS], entity_id) is not speaker:
                    raise web.HTTPConflict
                await speaker.submit(owner, int(seq), data)
        except TimeoutError:
            raise web.HTTPRequestTimeout from None
        return web.Response(status=204, headers={"Cache-Control": "no-store"})


def setup_talk(hass, entry):
    for cam in entry.runtime_data.cameras:
        if talk_enabled(entry, cam) and cam.peer.model in TALK_MODELS:
            if _REGISTERED not in hass.data:
                hass.http.register_view(TalkView)
                hass.data[_REGISTERED] = True
            cam.speaker = Speaker(cam)
            entry.async_on_unload(cam.speaker.close)
