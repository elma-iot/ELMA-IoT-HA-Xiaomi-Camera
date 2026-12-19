"""Private Home Assistant storage for one regional Xiaomi service session.

A separately stored Fernet key limits disclosure if just one file is copied.
Anyone able to read the whole configuration can access both. Protect backups.
"""

import base64
import hashlib
import json
import os
import re
import stat
import time
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_CAMERAS
from .wire.cloud import Service
from .wire.consumer import REGIONS

_COOKIE = r"[A-Za-z0-9_.~+/=%:@-]{1,8192}"
_SESSION = re.compile(
    rf"userId=([1-9][0-9]{{0,19}}); (?:cUserId={_COOKIE}; )?serviceToken={_COOKIE}"
)
_LIMIT = 32 * 1024


class StorageError(Exception):
    """No file contents, vendor errors or paths may reach a config flow."""


def account_id(service: Service) -> str:
    """Identify the account without putting the owner number in the registry."""
    source = f"{DOMAIN}|{service.region}|{service._owner}"
    return hashlib.sha256(source.encode("ascii")).hexdigest()


def _deserialize(record, region) -> Service:
    if (
        type(record) is not dict
        or set(record) != {"region", "owner", "cookie", "secret"}
        or any(type(value) is not str for value in record.values())
        or record["region"] != region
        or region not in REGIONS
        or not (match := _SESSION.fullmatch(record["cookie"]))
        or match[1] != record["owner"]
    ):
        raise StorageError
    try:
        key = base64.b64decode(record["secret"], validate=True)
    except ValueError:
        raise StorageError from None
    if not 8 <= len(key) <= 128:
        raise StorageError
    # The desktop lab's timer is local. The service can revoke its session at
    # any time. Reauthenticate on explicit rejection, never extend a media grant.
    return Service(region, record["cookie"], key, float("inf"), record["owner"])


def _unique_pairs(items):
    record = dict(items)
    if len(record) != len(items):
        raise StorageError
    return record


def consume_import(path: Path, region: str) -> Service:
    """Consume a fresh, one-use handoff from this integration's own QR client."""
    try:
        info = path.lstat()
        if (
            not (stat.S_ISREG(info.st_mode) or stat.S_ISFIFO(info.st_mode))
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) != 0o600
            or info.st_uid != os.geteuid()
            or path.parent.is_symlink()
        ):
            raise StorageError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            current = os.fstat(fd)
            if current != info or not os.path.samestat(current, info):
                raise StorageError
            path.unlink()
            if not 0 <= time.time() - current.st_mtime <= 300:
                raise StorageError
            # The SSH installer supplies a single atomic record via a private
            # FIFO. A process exit discards the contents, even on power loss.
            raw = (
                os.read(fd, 4097)
                if stat.S_ISFIFO(info.st_mode)
                else stream.read(_LIMIT + 1)
            )
            if stat.S_ISFIFO(info.st_mode) and (
                len(raw) > 4096 or not raw.endswith(b"\n")
            ):
                raise StorageError
        if not 0 < len(raw) <= _LIMIT:
            raise StorageError
        return _deserialize(json.loads(raw, object_pairs_hook=_unique_pairs), region)
    except (OSError, ValueError, AttributeError, RecursionError):
        raise StorageError from None


class SessionStore:
    """No secrets in config entry data, entity attributes, filenames or logs."""

    def __init__(self, hass: HomeAssistant, account: str):
        if type(account) is not str or not re.fullmatch("[a-f0-9]{64}", account):
            raise StorageError
        self.account = account
        root = f"{DOMAIN}.{account}"
        self._key = Store(hass, 1, root + ".key", private=True, atomic_writes=True)
        self._data = Store(hass, 1, root + ".session", private=True, atomic_writes=True)

    async def _cipher(self, *, create=False):
        row = await self._key.async_load()
        if row is None and create:
            row = {"key": Fernet.generate_key().decode("ascii")}
            await self._key.async_save(row)
            if await self._key.async_load() != row:
                raise StorageError
        if type(row) is not dict or type(row.get("key")) is not str:
            raise StorageError
        try:
            return Fernet(row["key"])
        except ValueError:
            raise StorageError from None

    async def save(self, service: Service, cameras: list[dict]):
        if (
            account_id(service) != self.account
            or type(cameras) is not list
            or not 1 <= len(cameras) <= MAX_CAMERAS
        ):
            raise StorageError
        auth = {
            "owner": service._owner,
            "region": service.region,
            "cookie": service._cookie,
            "secret": base64.b64encode(service._secret).decode("ascii"),
        }
        _deserialize(auth, service.region).close()
        plaintext = json.dumps({"auth": auth, "cameras": cameras}).encode("ascii")
        cipher = await self._cipher(create=True)
        data = {"payload": cipher.encrypt(plaintext).decode("ascii")}
        await self._data.async_save(data)
        # Core can log a disk write failure without raising it to the caller.
        if await self._data.async_load() != data:
            raise StorageError

    async def load(self, region: str) -> tuple[Service, list[dict]]:
        cipher = await self._cipher()
        data = await self._data.async_load()
        try:
            if type(data) is not dict or type(data.get("payload")) is not str:
                raise StorageError
            payload = json.loads(cipher.decrypt(data["payload"]))
            service = _deserialize(payload["auth"], region)
            cameras = payload["cameras"]
        except (InvalidToken, KeyError, TypeError, ValueError, RecursionError):
            raise StorageError from None
        if (
            account_id(service) != self.account
            or type(cameras) is not list
            or not 1 <= len(cameras) <= MAX_CAMERAS
        ):
            service.close()
            raise StorageError
        return service, cameras

    async def remove(self):
        await self._key.async_remove()
        await self._data.async_remove()
