"""Ephemeral keys for authorized CS2 grants. No files or networking."""

import secrets
import time
from dataclasses import dataclass, field
from typing import Protocol

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from nacl.bindings import crypto_box_beforenm
from nacl.exceptions import CryptoError
from nacl.public import PrivateKey

_MAX_BODY = 2 * 1024 * 1024


class SessionError(Exception):
    """An authorization or framing requirement failed."""


@dataclass(frozen=True, slots=True, repr=False)
class Permission:
    """Supplied exclusively by a trusted authorizer after verifying the response."""

    camera: str
    region: str
    client_public: bytes
    device_public: bytes
    vendor: int
    proof: bytes
    valid_until: float


class Authorizer(Protocol):
    async def __call__(
        self, camera: str, region: str, client_public: bytes
    ) -> Permission: ...


@dataclass(slots=True, repr=False)
class Session:
    """Short-lived lab session. The camera must verify the proof before streaming."""

    public: bytes
    proof: bytes = field(repr=False)
    _shared: bytes = field(repr=False)
    _deadline: float
    _active: bool = False

    @classmethod
    async def request(cls, camera: str, region: str, authorize: Authorizer):
        if not camera or not region:
            raise SessionError
        ephemeral = PrivateKey.generate()
        public = bytes(ephemeral.public_key)
        permission = await authorize(camera, region, public)
        if (
            not isinstance(permission, Permission)
            or permission.camera != camera
            or permission.region != region
            or permission.client_public != public
            or permission.vendor != 4
            or type(permission.proof) is not bytes
            or not 0 < len(permission.proof) <= 4096
            or type(permission.device_public) is not bytes
            or len(permission.device_public) != 32
            or not time.monotonic() < permission.valid_until < float("inf")
        ):
            raise SessionError
        try:
            shared = crypto_box_beforenm(permission.device_public, bytes(ephemeral))
        except (CryptoError, ValueError, RuntimeError):
            raise SessionError from None
        return cls(public, permission.proof, shared, permission.valid_until)

    def require_pending(self) -> None:
        if (
            self._active
            or not self.proof
            or not self._shared
            or time.monotonic() >= self._deadline
        ):
            self.close()
            raise SessionError

    def confirm(self, accepted: bool):
        if accepted is not True or not self.proof or time.monotonic() >= self._deadline:
            self.close()
            raise SessionError
        self.proof = b""
        self._active = True

    def close(self):
        self._active = False
        self.proof = b""
        self._shared = b""

    def _transform(self, prefix: bytes, body: bytes) -> bytes:
        if not self._active or time.monotonic() >= self._deadline:
            self.close()
            raise SessionError
        if len(prefix) != 8 or not 1 <= len(body) <= _MAX_BODY:
            raise SessionError
        # Legacy wire compatibility only. This format has no message authentication tag.
        engine = Cipher(
            algorithms.ChaCha20(self._shared, bytes(8) + prefix), mode=None
        ).encryptor()
        return engine.update(body) + engine.finalize()

    def encode(self, payload: bytes) -> bytes:
        prefix = secrets.token_bytes(8)
        return prefix + self._transform(prefix, payload)

    def decode(self, packet: bytes) -> bytes:
        if not 8 < len(packet) <= 8 + _MAX_BODY:
            raise SessionError
        return self._transform(packet[:8], packet[8:])
