"""Private Linux handoff for an independently authorized MPEG-TS source."""

import asyncio
import os
import re
import socket
import stat
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, aclosing
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

TransportSource = Callable[[], AbstractAsyncContextManager[AsyncIterator[bytes]]]
_CREDENTIALS = Struct("=iII")
_TS_SIZE = 188
_MAX_CHUNK = 256 * _TS_SIZE


class PlaybackError(RuntimeError):
    """A local playback prerequisite failed."""


def _supported() -> bool:
    return (
        sys.platform == "linux"
        and hasattr(socket, "SO_PEERCRED")
        and hasattr(asyncio, "start_unix_server")
    )


def _allowed(writer: asyncio.StreamWriter) -> bool:
    """Accept only a PyAV reader running inside the Core process."""
    sock = writer.get_extra_info("socket")
    if not _supported() or sock is None or sock.family != socket.AF_UNIX:
        return False
    try:
        raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _CREDENTIALS.size)
    except OSError:
        return False
    if not isinstance(raw, bytes) or len(raw) != _CREDENTIALS.size:
        return False
    pid, uid, _ = _CREDENTIALS.unpack(raw)
    return pid == os.getpid() and uid == os.geteuid()


def _secure_path(directory: str) -> str:
    path = os.path.join(directory, "feed.sock")
    info = os.lstat(directory)
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or stat.S_IMODE(info.st_mode) != 0o700
        or not re.fullmatch(r"/[a-zA-Z0-9_./-]{1,95}", path)
    ):
        raise PlaybackError("Unsafe socket directory")
    return path


class PrivatePlayback:
    """One private socket per confirmed view. No TCP or network fallback."""

    def __init__(self, source: TransportSource) -> None:
        if not callable(source):
            raise TypeError("Expected a transport source factory")
        self._source = source
        self._directory: TemporaryDirectory[str] | None = None
        self._server: asyncio.AbstractServer | None = None
        self._worker: asyncio.Task[None] | None = None
        self._client: asyncio.StreamWriter | None = None
        self._path = ""
        self._closed = False
        self.activity: Callable[[int], None] | None = None
        self._lock = asyncio.Lock()

    @property
    def uri(self) -> str:
        if self._closed or not self._server or not self._server.is_serving():
            raise PlaybackError("Private transport unavailable")
        return "unix://" + self._path

    async def open(self) -> None:
        """Bind inside a private directory before accepting any client."""
        async with self._lock:
            if self._closed or not _supported():
                raise PlaybackError("Private transport unavailable")
            if self._server:
                return
            ready = False
            try:
                self._directory = await asyncio.to_thread(
                    TemporaryDirectory, prefix="elma-"
                )
                self._path = await asyncio.to_thread(_secure_path, self._directory.name)
                self._server = await asyncio.start_unix_server(
                    self._accept, path=self._path, start_serving=False, limit=1024
                )
                await asyncio.to_thread(Path(self._path).chmod, 0o600)
                await self._server.start_serving()
                ready = True
            finally:
                if not ready:
                    await self._shutdown()

    def _accept(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        if self._closed or self._worker or not _allowed(writer):
            writer.close()
            return
        self._client = writer
        self._worker = asyncio.create_task(self._serve(reader, writer))
        self._worker.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        if not task.cancelled() and task.exception() is not None:
            # Stop accepting media after an unexpected adapter failure.
            self._closed = True
            if self._server:
                self._server.close()
        if self._client:
            self._client.close()
        self._client = None
        self._worker = None

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        # An EOF or unexpected client input ends even a stalled source read.
        send = asyncio.create_task(self._send(writer))
        watch = asyncio.create_task(reader.read(1))
        try:
            done, _ = await asyncio.wait(
                (send, watch), return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                task.result()
        except (ConnectionError, TimeoutError):
            pass
        finally:
            writer.close()
            send.cancel()
            watch.cancel()
            await asyncio.gather(send, watch, return_exceptions=True)

    async def _send(self, writer: asyncio.StreamWriter) -> None:
        active = False
        try:
            async with aclosing(self._packets()) as packets:
                async for data in packets:
                    async with asyncio.timeout(5):
                        writer.write(data)
                        await writer.drain()
                    if self.activity and not active:
                        active = True
                        self.activity(1)
                    await asyncio.sleep(0)
        finally:
            if self.activity and active:
                self.activity(-1)

    async def _packets(self):
        async with self._source() as packets:
            while True:
                async with asyncio.timeout(10):
                    data = await anext(packets, None)
                    if data is None:
                        return
                    if (
                        type(data) is not bytes
                        or not 0 < len(data) <= _MAX_CHUNK
                        or len(data) % _TS_SIZE
                        or any(data[i] != 0x47 for i in range(0, len(data), _TS_SIZE))
                    ):
                        raise PlaybackError("Invalid transport packet")
                yield data

    async def aclose(self) -> None:
        async with self._lock:
            await self._shutdown()

    async def _shutdown(self) -> None:
        self._closed = True
        if self._server:
            self._server.close()
        if self._client:
            self._client.close()
        if self._worker:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
        if self._server:
            await self._server.wait_closed()
            self._server = None
        if self._directory:
            await asyncio.to_thread(self._directory.cleanup)
            self._directory = None
        self._path = ""
