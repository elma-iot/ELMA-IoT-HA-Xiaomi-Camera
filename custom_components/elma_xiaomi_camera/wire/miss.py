"""MISS media session for a previously authorized, selected CS2 peer.

The caller is responsible for matching the grant to the selected camera address.
The optional movement controls use only the current, model-bound primary view.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from enum import IntEnum
from struct import Struct
from typing import Never, Protocol

from . import cs2
from .session import Session, SessionError

_HEADER = Struct("<IIIIQ8x")
_COMMAND = Struct(">I")
_AUTH = 0x100
_ACCEPT = 0x101
_START = 0x102
_STOP = 0x103
_MOTOR = 0x112
_MOTOR_STOP = -1001
_ZOOM = 530
_DIRECTIONS = {"left": 1, "right": 2, "up": 3, "down": 4}
_CW700S = "isa.camera.700sa"
_PTZ_MODELS = (_CW700S, "chuangmi.camera.029a02", "xiaomi.camera.c01a01")
# The pulse budget includes waiting for the start ACK. Keep it below the
# transport's UDP resend interval so a missing ACK cannot repeat a move.
_PULSE = 0.2
_BRAKE_TIMEOUT = 1.2
_ZOOM_TIMEOUT = 0.6
_PROTECTED = 0x1001
_PREFIX = 8
_CLAIMED: set[int] = set()
_CS2_STAGES = frozenset(
    {
        "discovery",
        "ready",
        "connect",
        "receive",
        "send",
        "backpressure",
        "framing",
        "command",
        "reply",
        "media",
        "closed",
    }
)


class Link(Protocol):
    mode: str

    async def command(self, command_id: int, payload: bytes) -> None: ...
    async def reply(self) -> tuple[int, bytes]: ...
    async def media(self) -> bytes: ...


class MissError(Exception):
    """Only fixed stage and reason labels are safe to include in reports."""

    def __init__(self, stage: str, reason: str):
        self.stage = stage
        self.reason = reason
        super().__init__(stage, reason)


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


@asynccontextmanager
async def _phase(stage: str, timeout: float) -> AsyncIterator[None]:
    """Bound one operation and discard exception text from lower layers."""
    try:
        async with asyncio.timeout(timeout):
            yield
        return
    except asyncio.CancelledError as exc:
        exc.stage = stage
        raise
    except MissError:
        raise
    except TimeoutError:
        reason = "timeout"
    except SessionError:
        reason = "invalid_session"
    except cs2.CS2Error as exc:
        reason = "cs2_" + exc.stage if exc.stage in _CS2_STAGES else "transport"
    except (ValueError, TypeError, RecursionError, OverflowError):
        reason = "invalid_data"
    except (EOFError, OSError, RuntimeError):
        reason = "transport"
    raise MissError(stage, reason) from None


def _object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _nonfinite(_: str) -> Never:
    raise ValueError


def _confirm(command: int, body: bytes) -> None:
    if type(command) is not int or command != _ACCEPT:
        raise MissError("authenticate", "unexpected_reply")
    if type(body) is not bytes or not 1 <= len(body) <= 4096:
        raise MissError("authenticate", "invalid_reply")
    try:
        result = json.loads(
            body.decode("utf-8"), object_pairs_hook=_object, parse_constant=_nonfinite
        )
    except (ValueError, RecursionError):
        # A JSONDecodeError retains the entire untrusted document.
        result = None
    if (
        not isinstance(result, dict)
        or result.get("result") != "success"
        or type(result.get("code", 0)) is not int
        or result.get("code", 0) != 0
        or "error" in result
    ):
        raise MissError("authenticate", "refused")


def _json(fields: dict) -> bytes:
    return json.dumps(fields, separators=(",", ":"), allow_nan=False).encode("ascii")


async def _authenticate(link: Link, session: Session) -> None:
    session.require_pending()
    if not re.fullmatch(rb"[!-~]{1,4096}", session.proof):
        raise MissError("authenticate", "invalid_proof")
    body = _json(
        {
            "public_key": session.public.hex(),
            "sign": session.proof.decode("ascii"),
            "uuid": "",
            "support_encrypt": 0,
        }
    )
    if len(body) > 1024:
        raise MissError("authenticate", "oversize")
    await link.command(_AUTH, body)
    _confirm(*await link.reply())
    session.confirm(True)


def _start_body(channel: int, quality: int, audio: bool) -> bytes:
    fields = (
        {"videoquality": quality}
        if channel == 0
        else {"videoquality": -1, "videoquality2": quality}
    )
    fields["enableaudio"] = int(audio)
    return _COMMAND.pack(_START) + _json(fields)


def _decode(
    record: bytes, session: Session, audio: bool, audio_codecs: set[Codec]
) -> Frame | None:
    if type(record) is not bytes or len(record) < _HEADER.size:
        raise MissError("media", "short_header")
    size, identifier, sequence, flags, timestamp = _HEADER.unpack_from(record)
    if size != len(record) - _HEADER.size or size <= _PREFIX:
        raise MissError("media", "invalid_length")
    if identifier not in Codec:
        raise MissError("media", "unsupported_codec")
    codec = Codec(identifier)
    if size - _PREFIX > (2 * 1024 * 1024 if codec.video else 64 * 1024):
        raise MissError("media", "oversize")
    if not codec.video:
        # Remember the numeric profile for this view only. A client that
        # did not opt into listening still discards the encrypted payload.
        audio_codecs.add(codec)
        if not audio:
            return None
    payload = session.decode(record[_HEADER.size :])
    return Frame(codec, sequence, flags, timestamp, payload)


class MissStream:
    """One consumer per authorized session. The enclosing context owns teardown."""

    def __init__(
        self,
        link: Link,
        session: Session,
        audio: bool,
        timeout: float,
        *,
        model: str | None = None,
    ):
        self.mode = link.mode
        self._link = link
        self._session = session
        self._audio = audio
        self._audio_codecs: set[Codec] = set()
        self._timeout = timeout
        self._active = True
        self._busy = False
        self._model = model
        self._control: asyncio.Task[None] | None = None
        self._halt = asyncio.Event()
        self._stop_pending = False

    def _check_model(self, model: str) -> None:
        if (
            type(model) is not str
            or model not in _PTZ_MODELS
            or type(self._model) is not str
            or self._model != model
        ):
            raise MissError("motion", "unsupported_model")
        if not self._active:
            raise MissError("motion", "unavailable")

    async def nudge(self, model: str, direction: str) -> None:
        """One short pulse. Never queue a move or replay it on reconnection."""
        self._check_model(model)
        if type(direction) is not str or direction not in _DIRECTIONS:
            raise MissError("motion", "invalid_direction")
        await self._control_once("nudge", _DIRECTIONS[direction])

    async def zoom(self, model: str, level: float) -> None:
        """Request one CW700S zoom level, with 2.8x at the telephoto switch."""
        self._check_model(model)
        # Command 530 takes integer tenths. Never round arbitrary inputs onto
        # another zoom level, or send the command to a different camera model.
        if model == _CW700S and type(level) is int and level in (1, 3, 6, 9):
            tenths = level * 10
        elif model == _CW700S and type(level) is float and level == 2.8:
            tenths = 28
        else:
            raise MissError("motion", "invalid_zoom")
        await self._control_once("zoom", tenths)

    async def stop_motion(self, model: str) -> None:
        """Stop only ELMA's own pulse, including a previous uncertain stop."""
        self._check_model(model)
        if self._control:
            self._halt.set()
            await self._join_control(self._control)
        elif self._stop_pending:
            await self._control_once("stop", 0)

    async def _control_once(self, action: str, value: int) -> None:
        if self._control or (self._stop_pending and action != "stop"):
            raise MissError("motion", "busy")
        self._halt = asyncio.Event()
        self._control = asyncio.create_task(self._drive(action, value))
        try:
            await self._join_control(self._control)
        finally:
            self._control = None

    async def _join_control(self, task: asyncio.Task[None]) -> None:
        # Repeated cancellation of the caller must not cancel an in-flight
        # stop. The child owns a bounded transport deadline in every phase.
        cancelled = None
        halt = self._halt
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError as exc:
                cancelled = exc
                halt.set()
            except MissError:
                break
        if cancelled is not None:
            if not task.cancelled():
                task.exception()
            raise cancelled
        task.result()

    async def _drive(self, action: str, value: int) -> None:
        if action == "stop":
            await self._brake()
            return
        if not self._active or self._halt.is_set():
            raise MissError("motion", "unavailable")
        # Do not let normal session expiration strand the motor mid-pulse.
        if self._session._deadline - time.monotonic() < _PULSE + _BRAKE_TIMEOUT + 1:
            raise MissError("motion", "expiring")
        if action == "zoom":
            async with _phase("zoom", min(self._timeout, _ZOOM_TIMEOUT)):
                body = _COMMAND.pack(_ZOOM) + _json({"value": value})
                await self._link.command(_PROTECTED, self._session.encode(body))
            return
        end = asyncio.get_running_loop().time() + _PULSE
        try:
            async with _phase("motion", min(self._timeout, _PULSE)):
                body = _COMMAND.pack(_MOTOR) + _json({"operation": value})
                packet = self._session.encode(body)
                # Delivery may already have happened if command() times out.
                self._stop_pending = True
                await self._link.command(_PROTECTED, packet)
            try:
                async with asyncio.timeout_at(end):
                    await self._halt.wait()
            except TimeoutError:
                pass
        finally:
            if self._stop_pending:
                await self._brake()

    async def _brake(self) -> None:
        async with _phase("motion_stop", _BRAKE_TIMEOUT):
            body = _COMMAND.pack(_MOTOR) + _json({"operation": _MOTOR_STOP})
            await self._link.command(_PROTECTED, self._session.encode(body))
        self._stop_pending = False

    async def _finish_control(self) -> None:
        """Drain any outstanding action before retiring this exact link."""
        self._halt.set()
        if self._control:
            try:
                await self._join_control(self._control)
            except MissError:
                # The requesting caller sees the error. A failed brake still
                # needs one last attempt before the authenticated link closes.
                pass
        if self._stop_pending:
            # The caller may still be returning from a failed command. No
            # other operation can start once the stream is marked inactive.
            await self._join_control(asyncio.create_task(self._brake()))

    def counters(self):
        if isinstance(self._link, cs2.CS2Connection):
            return self._link.counters()
        return {}

    async def read(self) -> Frame:
        if not self._active or self._busy:
            raise MissError("media", "unavailable")
        self._busy = True
        try:
            async with _phase("media", self._timeout):
                while True:
                    record = await self._link.media()
                    if not self._active:
                        raise MissError("media", "unavailable")
                    frame = _decode(
                        record, self._session, self._audio, self._audio_codecs
                    )
                    if frame is not None:
                        return frame
                    await asyncio.sleep(0)
        except (MissError, asyncio.CancelledError):
            self._active = False
            raise
        finally:
            self._busy = False


@asynccontextmanager
async def open_miss(
    host: str,
    session: Session,
    *,
    channel: int = 0,
    quality: int = 2,
    audio: bool = False,
    timeout: float = 10.0,
    model: str | None = None,
) -> AsyncIterator[MissStream]:
    """Consume a fresh grant, start one selected view, and always release it."""
    if type(session) is not Session or id(session) in _CLAIMED:
        raise MissError("grant", "invalid_session")
    _CLAIMED.add(id(session))
    stack = AsyncExitStack()
    stream = None
    completed = False
    try:
        if (
            type(channel) is not int
            or channel not in (0, 2)
            or type(quality) is not int
            or quality not in range(6)
            or type(audio) is not bool
            or type(timeout) not in (int, float)
            or not 0 < timeout <= 60
        ):
            raise MissError("options", "invalid_selection")
        async with _phase("grant", timeout):
            session.require_pending()
        async with _phase("connect", timeout):
            link = await stack.enter_async_context(cs2.open_cs2(host))
            if link.mode not in ("tcp", "udp"):
                raise MissError("connect", "invalid_mode")
        async with _phase("authenticate", timeout):
            await _authenticate(link, session)
        async with _phase("start", timeout):
            if isinstance(link, cs2.CS2Connection):
                link.start_view()
            packet = session.encode(_start_body(channel, quality, audio))
            stream = MissStream(
                link, session, audio, timeout, model=model if channel == 0 else None
            )
            await link.command(_PROTECTED, packet)
        yield stream
        completed = True
    finally:
        # Terminate a possibly accepted start even when its acknowledgement was lost.
        try:
            try:
                if stream is not None:
                    stream._active = False
                    try:
                        await stream._finish_control()
                    finally:
                        async with _phase("stop", min(timeout, 2.0)):
                            await link.command(
                                _PROTECTED, session.encode(_COMMAND.pack(_STOP))
                            )
            finally:
                async with _phase("release", 2.0):
                    await stack.aclose()
        except MissError:
            if completed:
                raise
        finally:
            session.close()
            _CLAIMED.discard(id(session))
