"""Targeted LAN identity for the Home Assistant client."""

import asyncio
import re
import socket
from dataclasses import dataclass

from .. import lan
from .session import SessionError


class BindingError(SessionError):
    """Only fixed labels may leave the selection boundary."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


async def selected_id(host: str) -> str:
    """Read only the device number for a targeted, owner-initiated inventory query."""
    loop = asyncio.get_running_loop()
    try:
        address = lan.validate_host(host)
        async with asyncio.timeout(3):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_TTL, 1)
                sock.setblocking(False)
                await loop.sock_connect(sock, (address, 54321))
                for attempt in range(2):
                    await loop.sock_sendall(
                        sock, bytes.fromhex("21310020") + bytes([255]) * 28
                    )
                    try:
                        async with asyncio.timeout(1.4):
                            packet = await loop.sock_recv(sock, 33)
                        break
                    except TimeoutError:
                        if attempt:
                            raise
        lan.parse_reply(packet, 0.0)
        return str(int.from_bytes(packet[8:12], "big"))
    except (OSError, lan.ProbeError):
        raise BindingError("probe_failed") from None


def _did(value: object) -> int | None:
    if type(value) is str and re.fullmatch(r"[1-9][0-9]{0,9}", value):
        value = int(value)
    if type(value) is int and 0 < value < 0xFFFFFFFF:
        return value
    return None


def _mac(value: object) -> bytes | None:
    """Compare six octets, accepting only compact or consistently delimited text."""
    if type(value) is not str or not re.fullmatch(
        r"(?:[0-9A-Fa-f]{12}|[0-9A-Fa-f]{2}([:-])[0-9A-Fa-f]{2}(?:\1[0-9A-Fa-f]{2}){4})",
        value,
    ):
        return None
    result = bytes.fromhex(value.replace(":", "").replace("-", ""))
    return None if result[0] & 1 or not any(result) else result


@dataclass(slots=True, frozen=True, repr=False)
class LocalSelection:
    """A short lived address binding, never a source of streaming authority."""

    host: str
    did: str
    mac: bytes
    expires: float
