"""One read-only unicast miIO greeting. A response is not authentication."""

import asyncio
import hashlib
import ipaddress
import socket
import time
from dataclasses import dataclass, field

_PRIVATE = tuple(
    map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
)
_HEADER = bytes.fromhex("21310020")
_GREETING = _HEADER + bytes([255]) * 28


class ProbeError(Exception):
    """A matching reply could not be obtained."""


@dataclass(frozen=True, slots=True)
class Probe:
    identity: str = field(repr=False)
    latency_ms: float


def validate_host(host: str) -> str:
    """Never route a camera probe to an arbitrary hostname or internet address."""
    if not isinstance(host, str):
        raise ProbeError
    try:
        address = ipaddress.IPv4Address(host)
    except ipaddress.AddressValueError:
        raise ProbeError from None
    if not any(address in network for network in _PRIVATE) or address.packed[-1] in (
        0,
        255,
    ):
        raise ProbeError
    return str(address)


def parse_reply(packet: bytes, elapsed_ms: float) -> Probe:
    if len(packet) != 32 or packet[:4] != _HEADER:
        raise ProbeError
    did = packet[8:12]
    if int.from_bytes(did, "big") in (0, 0xFFFFFFFF):
        raise ProbeError
    # Bytes 16..31 may be sensitive. Never persist, parse or display that field.
    identity = hashlib.sha256(b"elma-miio-v1\0" + did).hexdigest()
    return Probe(identity, round(elapsed_ms, 2))


async def async_probe(host: str) -> Probe:
    ip = validate_host(host)
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(3):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setblocking(False)
                await loop.sock_connect(sock, (ip, 54321))
                start = time.monotonic()
                await loop.sock_sendall(sock, _GREETING)
                packet = await loop.sock_recv(sock, 33)
                return parse_reply(packet, (time.monotonic() - start) * 1000)
    except OSError:
        raise ProbeError from None
