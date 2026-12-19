"""Read-only MISS media session for a previously authorized, selected CS2 peer.

The caller is responsible for matching the grant to the selected camera address.
No account login, discovery, relay, camera configuration or recording here.
"""

import asyncio
import json
import re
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


def _decode(record: bytes, session: Session, audio: bool) -> Frame | None:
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
    if not codec.video and not audio:
        return None
    payload = session.decode(record[_HEADER.size :])
    return Frame(codec, sequence, flags, timestamp, payload)


class MissStream:
    """One consumer per authorized session. The enclosing context owns teardown."""

    def __init__(self, link: Link, session: Session, audio: bool, timeout: float):
        self.mode = link.mode
        self._link = link
        self._session = session
        self._audio = audio
        self._timeout = timeout
        self._active = True
        self._busy = False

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
                    frame = _decode(record, self._session, self._audio)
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
            stream = MissStream(link, session, audio, timeout)
            await link.command(_PROTECTED, packet)
        yield stream
        completed = True
    finally:
        # Terminate a possibly accepted start even when its acknowledgement was lost.
        try:
            try:
                if stream is not None:
                    stream._active = False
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
