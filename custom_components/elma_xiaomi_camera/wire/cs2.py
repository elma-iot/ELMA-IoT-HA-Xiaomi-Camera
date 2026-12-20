"""Experimental peer-only CS2 transport for an independently authorized caller.

Framing alone cannot authenticate a camera. The caller selects the known LAN
address and owns authorization, command contents, media handling and stopping
its own stream. No cloud access, relay, logging or persistence here.
"""

import asyncio
import socket
from collections import deque
from collections.abc import AsyncIterator
from contextlib import ExitStack, asynccontextmanager, suppress
from ipaddress import IPv4Address, IPv4Network
from struct import Struct
from time import monotonic
from typing import Never

_PRIVATE = tuple(
    IPv4Network(prefix) for prefix in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_QUERY = bytes.fromhex("f1300000")
_RESPONSE = bytes.fromhex("f1410014")
_DATA = Struct("!HHBBH")
_LENGTH = Struct("!I")
MAX_DATAGRAM = 4096
MAX_RECORD = 2 * 1024 * 1024 + 40  # MISS header + prefix + payload
_WINDOW = 32
_MEDIA_WINDOW = 256
_GAP_WAIT = 0.6
_MISS_PREFIX = Struct("<II")
_SPEAKER_HEADER = Struct("<II8xQ8x")
_MAX_OUTPUT = 128
_MAX_AGE = 3.0
_ORDERED_AGE = 9.0


class FrameError(ValueError):
    """An invalid limit, peer, or frame. Never include packet data in errors."""


def _target(host: str) -> str:
    if not isinstance(host, str):
        raise FrameError("Expected a private IPv4 address")
    try:
        address = IPv4Address(host)
    except ValueError:
        raise FrameError("Expected a private IPv4 address") from None
    if address.packed[-1] in (0, 255) or not any(
        address in network for network in _PRIVATE
    ):
        raise FrameError("Expected a private unicast address")
    return str(address)


async def async_discover(host: str) -> bool:
    """Send one unicast query and discard the opaque reply body immediately."""
    address = _target(host)
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(3):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setblocking(False)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
                await loop.sock_sendto(sock, _QUERY, (address, 32108))
                # The camera may reply from a different port. Never echo the reply.
                for _ in range(8):
                    packet, (source, port) = await loop.sock_recvfrom(sock, 25)
                    if (
                        source == address
                        and 0 < port <= 65535
                        and len(packet) == 24
                        and packet.startswith(_RESPONSE)
                    ):
                        return True
    except OSError:
        return False
    return False


def _media_start(fragment: bytes) -> bool:
    """Recognize a fresh MISS envelope only at a datagram boundary after loss."""
    if len(fragment) < _LENGTH.size + _MISS_PREFIX.size:
        return False
    (length,) = _LENGTH.unpack_from(fragment)
    size, codec = _MISS_PREFIX.unpack_from(fragment, _LENGTH.size)
    if size <= 8 or length != 32 + size or length > MAX_RECORD:
        return False
    return codec in (4, 5) or (codec in (1027, 1032) and size <= 65536 + 8)


class DatagramRecords:
    """Reassemble opaque records for one fixed peer and channel.

    A caller supplies the expected first sequence and a trusted peer separately.
    Any framing error invalidates this instance until a fresh boundary is known.
    """

    def __init__(
        self,
        peer: tuple[str, int],
        channel: int,
        first_sequence: int = 0,
        *,
        udp_media: bool = False,
    ) -> None:
        if type(peer) is not tuple or len(peer) != 2:
            raise FrameError("Invalid peer")
        address, port = peer
        if type(port) is not int or not 0 < port <= 65535:
            raise FrameError("Invalid peer port")
        if type(channel) is not int or channel not in (0, 2, 3):
            raise FrameError("Invalid channel")
        if type(udp_media) is not bool or (udp_media and channel == 0):
            raise FrameError("Invalid recovery mode")
        if type(first_sequence) is not int or not 0 <= first_sequence <= 65535:
            raise FrameError("Invalid initial sequence")
        self._peer = _target(address), port
        self._channel = channel
        self._next = first_sequence
        self._pending: dict[int, bytes] = {}
        self._partial = bytearray()
        self._since: float | None = None
        self._failed = False
        self._udp_media = udp_media
        self._gap_since: float | None = None
        self._seeking = False
        self.losses = self.peak_pending = 0

    def _recover(self) -> None:
        """An unrepaired gap invalidates all preceding partial record bytes."""
        self._partial.clear()
        self._since = self._gap_since = None
        self.losses += 1
        self._seeking = True
        # Start as close to live as possible. Only a contiguous suffix can
        # contribute bytes. Never search inside encrypted fragment bodies.
        last = max(self._pending, key=lambda seq: (seq - self._next) & 0xFFFF)
        seq = last
        while seq in self._pending:
            if _media_start(self._pending[seq]):
                self._pending = {
                    n: payload
                    for n, payload in self._pending.items()
                    if (n - seq) & 0xFFFF <= (last - seq) & 0xFFFF
                }
                self._next = seq
                return
            seq = (seq - 1) & 0xFFFF
        self._pending.clear()
        self._next = (last + 1) & 0xFFFF

    def _drain_media(
        self, distance: int, now: float, expired: bool
    ) -> tuple[bytes, ...]:
        """Wait briefly for a retransmission, then abandon the damaged record."""
        if distance and self._gap_since is None:
            self._gap_since = now
        if (
            expired
            or distance > _MEDIA_WINDOW
            or (self._gap_since is not None and now - self._gap_since >= _GAP_WAIT)
        ):
            self._recover()
        if self._next not in self._pending:
            self.peak_pending = max(self.peak_pending, len(self._pending))
            return ()
        records = []
        while self._next in self._pending:
            fragment = self._pending.pop(self._next)
            self._next = (self._next + 1) & 0xFFFF
            if self._seeking:
                if not _media_start(fragment):
                    continue
                self._seeking = False
            self._partial.extend(fragment)
            records.extend(self._extract(now))
            if len(records) > _MAX_OUTPUT:
                del records[:-_MAX_OUTPUT]
                self.losses += 1
        if not self._pending:
            self._gap_since = None
        return tuple(records)

    def _fail(self) -> Never:
        self._pending.clear()
        self._partial.clear()
        self._failed = True
        raise FrameError("Invalid, incomplete or expired record sequence")

    def feed(self, datagram: bytes, source: tuple[str, int]) -> tuple[bytes, ...]:
        """Return completed records only. Ignore foreign peers and stale duplicates."""
        if self._failed:
            self._fail()
        if source != self._peer:
            return ()
        now = monotonic()
        expired = self._since is not None and now - self._since >= _MAX_AGE
        if expired and not self._udp_media:
            self._fail()
        if (
            type(datagram) is not bytes
            or not _DATA.size < len(datagram) <= MAX_DATAGRAM
        ):
            self._fail()
        tag, size, marker, channel, seq = _DATA.unpack_from(datagram)
        if tag != 0xF1D0 or size != len(datagram) - 4 or marker != 0xD1:
            self._fail()
        if channel != self._channel:
            return ()
        distance = (seq - self._next) & 0xFFFF
        if distance >= 0x8000:
            return ()
        if not self._udp_media and distance > _WINDOW:
            self._fail()
        fragment = datagram[_DATA.size :]
        if seq in self._pending and self._pending[seq] != fragment:
            self._fail()
        self._pending[seq] = fragment
        if self._udp_media:
            return self._drain_media(distance, now, expired)
        while self._next in self._pending:
            self._partial.extend(self._pending.pop(self._next))
            self._next = (self._next + 1) & 0xFFFF

        return self._extract(now)

    def feed_ordered(self, fragment: bytes) -> tuple[bytes, ...]:
        """TCP already guarantees ordering. Its data sequence need not advance."""
        now = monotonic()
        if (
            self._failed
            or not 0 < len(fragment) <= MAX_DATAGRAM - _DATA.size
            or self._since is not None
            and now - self._since >= _ORDERED_AGE
        ):
            self._fail()
        self._partial.extend(fragment)
        return self._extract(now)

    def _extract(self, now: float) -> tuple[bytes, ...]:
        limit = MAX_RECORD if self._channel else 65536
        offset = 0
        records = []
        while len(self._partial) - offset >= _LENGTH.size:
            (length,) = _LENGTH.unpack_from(self._partial, offset)
            if not 1 <= length <= limit:
                self._fail()
            start = offset + _LENGTH.size
            if start + length > len(self._partial):
                break
            if len(records) >= _MAX_OUTPUT:
                self._fail()
            offset = start + length
            records.append(bytes(self._partial[start:offset]))
        del self._partial[:offset]
        if not self._partial and not self._pending:
            self._since = None
        elif self._since is None or records:
            self._since = now
        return tuple(records)


class CS2Error(RuntimeError):
    """Only a fixed stage name may leave this transport on failure."""

    def __init__(self, stage: str) -> None:
        super().__init__(stage)
        self.stage = stage


_Peer = tuple[str, int]
_TCP = Struct("!HB5x")
_ACK = Struct("!HHBBHH")
_PING = bytes.fromhex("f1e00000")
_PONG = bytes.fromhex("f1e10000")
_CLOSE = bytes.fromhex("f1f00000")
_CLOSED = bytes.fromhex("f1f10000")
_RETRY = 0.8
_ATTEMPTS = 3
_READ_TIMEOUT = 10.0
_MAX_QUEUED_MEDIA = 4 * 1024 * 1024
_DRAIN_TIMEOUT = 1.5


def _local_socket(stack: ExitStack, kind: int) -> socket.socket:
    sock = stack.enter_context(socket.socket(socket.AF_INET, kind))
    if kind == socket.SOCK_DGRAM:
        # High-resolution IDRs arrive in bursts, particularly over CS2/UDP.
        # The OS may cap the request. Keep the existing application bounds.
        with suppress(OSError):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
    sock.setblocking(False)
    return sock


async def _offer(
    sock: socket.socket, peer: _Peer, challenge: bytes = _QUERY
) -> tuple[bytes, _Peer]:
    """Pin the first response port. Accept no redirects in the ready packet."""
    loop = asyncio.get_running_loop()
    discovering = challenge == _QUERY
    for _ in range(_ATTEMPTS):
        offered = None
        try:
            async with asyncio.timeout(_RETRY) as deadline:
                await loop.sock_sendto(sock, challenge, peer)
                for _ in range(32):
                    packet, source = await loop.sock_recvfrom(sock, 257)
                    if source[0] != peer[0] or not 1024 <= source[1] <= 65535:
                        continue
                    if discovering:
                        if len(packet) == 24 and packet.startswith(_RESPONSE):
                            return packet, source
                    elif (
                        source == peer
                        and 16 <= len(packet) <= 256
                        and int.from_bytes(packet[2:4], "big") == len(packet) - 4
                    ):
                        if packet[:2] == b"\xf1\x43":
                            return packet, source
                        if packet[:2] == b"\xf1\x42" and offered is None:
                            offered = packet
                            # Allow a brief interval for a preferred TCP offer.
                            deadline.reschedule(loop.time() + 0.08)
        except TimeoutError:
            pass
        if offered is not None:
            return offered, peer
    raise CS2Error("discovery" if discovering else "ready")


class CS2Connection:
    """One selected camera, one receive task, and two bounded consumer queues."""

    def __init__(self, sock: socket.socket, peer: _Peer, mode: str) -> None:
        self.mode = mode
        self._sock = sock
        self._peer = peer
        self._loop = asyncio.get_running_loop()
        self._channels = {ch: DatagramRecords(peer, ch) for ch in (0, 2, 3)}
        self._commands: asyncio.Queue[bytes] = asyncio.Queue(maxsize=8)
        self._frames: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)
        self._queued_bytes = 0
        self._space = asyncio.Event()
        self._viewing = False
        self._udp_epochs: deque[int] = deque()
        self._udp_epoch = self._udp_delivered = self._udp_drops = 0
        self._udp_peak = 0
        self._notifications = self._tcp_waits = 0
        self._peak_frames = self._peak_bytes = 0
        self._command_lock = asyncio.Lock()
        self._write_lock = asyncio.Lock()
        self._sequence = 0
        self._speaker_sequence = 0
        self._expected: int | None = None
        self._acked = asyncio.Event()
        self._stage: str | None = None
        self._next_ping = 0.0
        self._reader = asyncio.create_task(self._receive(), name="cs2-reader")

    def _finish(self, stage: str) -> None:
        if self._stage is None:
            self._stage = stage
            self._acked.set()
            self._space.set()
            self._frames.shutdown(immediate=True)
            self._udp_epochs.clear()
            self._commands.shutdown(immediate=True)
            self._queued_bytes = 0
            self._channels.clear()

    async def _send(self, packet: bytes) -> None:
        try:
            async with asyncio.timeout(1), self._write_lock:
                if self._stage and packet != _CLOSE:
                    raise CS2Error(self._stage)
                if self.mode == "tcp":
                    data = _TCP.pack(len(packet), 0x68) + packet
                    await self._loop.sock_sendall(self._sock, data)
                else:
                    await self._loop.sock_sendto(self._sock, packet, self._peer)
        except OSError:
            raise CS2Error("send") from None

    async def _exact(self, length: int) -> bytes:
        parts = bytearray()
        while len(parts) < length:
            block = await self._loop.sock_recv(self._sock, length - len(parts))
            if not block:
                raise CS2Error("closed")
            parts.extend(block)
        return bytes(parts)

    async def _read(self) -> bytes:
        if self.mode == "tcp":
            length, marker = _TCP.unpack(await self._exact(_TCP.size))
            if marker != 0x68 or not 4 <= length <= MAX_DATAGRAM:
                raise CS2Error("framing")
            return await self._exact(length)
        for _ in range(32):
            packet, peer = await self._loop.sock_recvfrom(self._sock, MAX_DATAGRAM + 1)
            if peer == self._peer:
                return packet
        raise CS2Error("receive")

    async def _receive(self) -> None:
        try:
            count = 0
            while not self._stage:
                async with asyncio.timeout(_READ_TIMEOUT):
                    packet = await self._read()
                await self._dispatch(packet)
                count += 1
                if count % 32 == 0:
                    await asyncio.sleep(0)
        except CS2Error as exc:
            self._finish(exc.stage)
        except FrameError:
            self._finish("framing")
        except OSError:
            self._finish("receive")
        finally:
            self._finish("closed")

    async def _dispatch(self, packet: bytes) -> None:
        if (
            not 4 <= len(packet) <= MAX_DATAGRAM
            or packet[0] != 0xF1
            or int.from_bytes(packet[2:4], "big") != len(packet) - 4
        ):
            raise CS2Error("framing")
        if packet == _PING:
            await self._send(_PONG)
        elif packet == _CLOSE:
            await self._send(_CLOSED)
            raise CS2Error("closed")
        elif packet[1] == 0xD1:
            self._ack(packet)
        elif packet[1] == 0xD0:
            await self._data(packet)
        elif packet != _PONG and packet[1] not in (0x42, 0x43, 0xF1):
            raise CS2Error("framing")

    def _ack(self, packet: bytes) -> None:
        if len(packet) < _ACK.size or packet[4] != 0xD1:
            raise CS2Error("framing")
        count = int.from_bytes(packet[6:8], "big")
        if not 1 <= count <= 128 or len(packet) != 8 + count * 2:
            raise CS2Error("framing")
        if self.mode == "udp" and packet[5] == 0 and self._expected is not None:
            for offset in range(8, len(packet), 2):
                if int.from_bytes(packet[offset : offset + 2], "big") == self._expected:
                    self._acked.set()
                    return

    async def _data(self, packet: bytes) -> None:
        if len(packet) <= _DATA.size or packet[4] != 0xD1:
            raise CS2Error("framing")
        _, _, _, channel, seq = _DATA.unpack_from(packet)
        parser = self._channels.get(channel)
        if parser is None:
            return
        if self.mode == "udp":
            previous = parser.losses
            records = parser.feed(packet, self._peer)
            self._udp_epoch += parser.losses - previous
            self._udp_peak = max(self._udp_peak, parser.peak_pending)
            await self._send(_ACK.pack(0xF1D1, 6, 0xD1, channel, 1, seq))
        else:
            records = parser.feed_ordered(packet[_DATA.size :])
        if self._loop.time() >= self._next_ping:
            self._next_ping = self._loop.time() + 1.0
            await self._send(_PING)
        for record in records:
            if len(record) < (4 if channel == 0 else 32):
                raise CS2Error("framing")
            if channel:
                await self._enqueue(record)
            elif self._viewing:
                # After authentication, control writes do not await a semantic response.
                # Do not accumulate unsolicited control records behind media.
                self._notifications += 1
            else:
                if self._commands.full():
                    raise CS2Error("backpressure")
                self._commands.put_nowait(record)

    def start_view(self):
        """Called exactly after the positive MISS reply has been consumed."""
        if self._stage or self._viewing:
            raise CS2Error(self._stage or "command")
        self._viewing = True
        if self.mode == "udp":
            for channel in (2, 3):
                self._channels[channel] = DatagramRecords(
                    self._peer, channel, udp_media=True
                )
        while not self._commands.empty():
            self._commands.get_nowait()
            self._notifications += 1

    def counters(self):
        stats = {
            "control_notifications": self._notifications,
            "tcp_waits": self._tcp_waits,
            "peak_records": self._peak_frames,
            "peak_queue_bytes": self._peak_bytes,
        }
        if self.mode == "udp":
            stats.update(
                udp_discontinuities=self._udp_delivered,
                udp_peak_pending=self._udp_peak,
                udp_queue_drops=self._udp_drops,
            )
        return stats

    async def _enqueue(self, record):
        # One producer. Let TCP flow control absorb bursts, without allowing
        # unlimited memory growth or blocking UDP acknowledgements.
        def full():
            return (
                self._frames.full()
                or self._queued_bytes + len(record) > _MAX_QUEUED_MEDIA
            )

        if self.mode == "udp" and self._viewing and full():
            # Don't stall ACKs behind an active viewer. Retire the stale
            # backlog and mark the next delivery for decoder reset.
            self._udp_epoch += 1
            while not self._frames.empty():
                self._queued_bytes -= len(self._frames.get_nowait())
                self._udp_epochs.popleft()
                self._udp_drops += 1
        if full():
            if self.mode != "tcp" or len(record) > _MAX_QUEUED_MEDIA:
                raise CS2Error("backpressure")
            self._tcp_waits += 1
            try:
                async with asyncio.timeout(_DRAIN_TIMEOUT):
                    while full() and not self._stage:
                        self._space.clear()
                        await self._space.wait()
            except TimeoutError:
                raise CS2Error("backpressure") from None
        if self._stage:
            raise CS2Error(self._stage)
        self._frames.put_nowait(record)
        if self.mode == "udp":
            self._udp_epochs.append(self._udp_epoch)
        self._queued_bytes += len(record)
        self._peak_frames = max(self._peak_frames, self._frames.qsize())
        self._peak_bytes = max(self._peak_bytes, self._queued_bytes)

    async def command(self, command_id: int, payload: bytes) -> None:
        """Send a signed request or protected envelope. Retry only identical UDP bytes."""
        if (
            type(command_id) is not int
            or command_id not in (0x100, 0x1001)
            or type(payload) is not bytes
            or not 1 <= len(payload) <= 1184
        ):
            raise CS2Error("command")
        try:
            async with asyncio.timeout(5), self._command_lock:
                if self._stage:
                    raise CS2Error(self._stage)
                sequence = self._sequence
                self._sequence = (sequence + 1) & 0xFFFF
                body = (
                    _LENGTH.pack(len(payload) + 4) + _LENGTH.pack(command_id) + payload
                )
                packet = _DATA.pack(0xF1D0, len(body) + 4, 0xD1, 0, sequence) + body
                if self.mode == "tcp":
                    await self._send(packet)
                    return
                self._expected = sequence
                self._acked.clear()
                try:
                    for _ in range(_ATTEMPTS):
                        await self._send(packet)
                        try:
                            async with asyncio.timeout(_RETRY):
                                await self._acked.wait()
                        except TimeoutError:
                            continue
                        if self._stage:
                            raise CS2Error(self._stage)
                        return
                finally:
                    self._expected = None
        except TimeoutError:
            pass
        raise CS2Error("command")

    async def _send_speaker_opus(self, protected: bytes, timestamp_ms: int) -> None:
        """One bounded, encrypted Opus record on the active TCP view's channel 3."""
        if (
            self.mode != "tcp"
            or type(protected) is not bytes
            or not 8 < len(protected) <= 520
        ):
            raise CS2Error("send")
        await self._speaker_record(protected, timestamp_ms, 1032)

    async def _send_speaker_pcma(self, protected: bytes, timestamp_ms: int) -> None:
        """One 40 ms A-law record on the selected Mi 360 UDP link. Never retry audio."""
        if self.mode != "udp" or type(protected) is not bytes or len(protected) != 648:
            raise CS2Error("send")
        await self._speaker_record(protected, timestamp_ms, 1027)

    async def _speaker_record(
        self, protected: bytes, timestamp_ms: int, codec: int
    ) -> None:
        if (
            self._stage
            or not self._viewing
            or type(timestamp_ms) is not int
            or not 0 < timestamp_ms < 1 << 64
        ):
            raise CS2Error("send")
        header = _SPEAKER_HEADER.pack(len(protected), codec, timestamp_ms)
        record = _LENGTH.pack(len(header) + len(protected)) + header + protected
        frame = _DATA.pack(0xF1D0, len(record) + 4, 0xD1, 3, self._speaker_sequence)
        self._speaker_sequence = (self._speaker_sequence + 1) & 0xFFFF
        await self._send(frame + record)

    async def _take(self, queue: asyncio.Queue[bytes], stage: str) -> bytes:
        try:
            async with asyncio.timeout(_READ_TIMEOUT):
                return await queue.get()
        except (asyncio.QueueShutDown, TimeoutError):
            raise CS2Error(self._stage or stage) from None

    async def reply(self) -> tuple[int, bytes]:
        """Accept either byte order for the expected authentication reply ID."""
        record = await self._take(self._commands, "reply")
        code = int.from_bytes(record[:4], "little")
        if record[:4] == b"\0\0\x01\x01":
            code = 0x101
        return code, record[4:]

    async def media(self) -> bytes:
        """Return one complete opaque MISS record from channel two or three."""
        record = await self._take(self._frames, "media")
        if self.mode == "udp":
            self._udp_delivered = self._udp_epochs.popleft()
        self._queued_bytes -= len(record)
        self._space.set()
        return record

    async def _close(self) -> None:
        remote_closed = self._stage == "closed"
        self._finish("closed")
        self._reader.cancel()
        with suppress(TimeoutError, CS2Error):
            async with asyncio.timeout(1):
                await asyncio.gather(self._reader, return_exceptions=True)
                if not remote_closed:
                    await self._send(_CLOSE)


@asynccontextmanager
async def open_cs2(host: str) -> AsyncIterator[CS2Connection]:
    """Negotiate a direct transport with a single selected private IPv4 camera."""
    with ExitStack() as stack:
        stage = "discovery"
        try:
            address = _target(host)
            udp = _local_socket(stack, socket.SOCK_DGRAM)
            async with asyncio.timeout(5):
                challenge, peer = await _offer(udp, (address, 32108))
                stage = "ready"
                ready, _ = await _offer(udp, peer, challenge)
            if ready[1] == 0x43:
                stage = "connect"
                sock = _local_socket(stack, socket.SOCK_STREAM)
                async with asyncio.timeout(3):
                    await asyncio.get_running_loop().sock_connect(sock, peer)
                udp.close()
                mode = "tcp"
            else:
                sock, mode = udp, "udp"
        except (FrameError, OSError):
            raise CS2Error(stage) from None
        connection = CS2Connection(sock, peer, mode)
        try:
            yield connection
        finally:
            await connection._close()
