"""Selected-camera grant validation. No passwords, HTTP implementation or disk cache."""

import re
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

from .session import Permission, SessionError

REGIONS = frozenset({"cn", "de", "i2", "in", "ru", "sg", "tw", "us"})
_MODELS = frozenset(
    {
        "isa.camera.700sa",
        "isa.camera.hlzoom",
        "chuangmi.camera.029a02",
        "xiaomi.camera.c01a01",
    }
)


def origin(region: str) -> str:
    if region not in REGIONS:
        raise SessionError
    prefix = "" if region == "cn" else region + "."
    return f"https://{prefix}api.io.mi.com"


def check_destination(url: str, region: str) -> None:
    """No follow-on requests, credential-bearing URLs or partial origin matches."""
    if url not in {
        origin(region) + "/app/v2/home/device_list_page",
        origin(region) + "/app/home/device_list",
        origin(region) + "/app/v2/homeroom/gethome_merged",
        origin(region) + "/app/v2/device/miss_get_vendor",
        origin(region) + "/app/miotspec/prop/get",
        origin(region) + "/app/miotspec/prop/set",
    }:
        raise SessionError


def validate_login_origin(url: str) -> None:
    """First filter only. Never follow a URL solely because this check passes."""
    if not url.isascii() or not url.isprintable() or " " in url or "\\" in url:
        raise SessionError
    try:
        parts = urlsplit(url)
    except ValueError:
        raise SessionError from None
    if (
        parts.scheme != "https"
        or parts.netloc != "account.xiaomi.com"
        or parts.fragment
        or parts.path not in {"/pass/serviceLogin", "/longPolling/loginUrl"}
    ):
        raise SessionError


@dataclass(frozen=True, slots=True, repr=False)
class Peer:
    did: str
    model: str
    region: str
    firmware: str | None


def select_peer(page: dict, region: str, did: str, host: str) -> Peer:
    """Require exact agreement with the selected LAN identity, without retaining the page."""
    origin(region)
    if not re.fullmatch(r"[1-9]\d{0,19}", did, re.ASCII):
        raise SessionError
    records = page.get("list")
    if not isinstance(records, list) or len(records) > 1024:
        raise SessionError
    selected = [
        item for item in records if isinstance(item, dict) and item.get("did") == did
    ]
    if len(selected) != 1 or selected[0].get("localip") != host:
        raise SessionError
    row = selected[0]
    model = row.get("model")
    if not isinstance(model, str) or model not in _MODELS:
        raise SessionError
    firmware = row.get("fw_version")
    if not isinstance(firmware, str) or not re.fullmatch(
        r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,4}(?:_[0-9]{1,6})?", firmware
    ):
        firmware = None
    return Peer(did, model, region, firmware)


class AuthorizedService(Protocol):
    """Requires prior authenticated, request-correlated and authorized transport."""

    async def call(self, url: str, fields: dict[str, str]) -> dict: ...


class GrantError(SessionError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(slots=True, repr=False)
class GrantBroker:
    """Bind a single selected device to a single fresh media authorization request."""

    service: AuthorizedService
    selected: Peer
    expires: float
    used: bool = False

    async def __call__(
        self, camera: str, region: str, client_public: bytes
    ) -> Permission:
        if (
            self.used
            or self.selected.did != camera
            or self.selected.region != region
            or not time.monotonic() < self.expires < float("inf")
            or type(client_public) is not bytes
            or len(client_public) != 32
        ):
            raise SessionError
        self.used = True
        endpoint = origin(region) + "/app/v2/device/miss_get_vendor"
        check_destination(endpoint, region)
        data = await self.service.call(
            endpoint,
            {
                "did": camera,
                "app_pubkey": client_public.hex(),
                "support_vendors": "TUTK_CS2_MTP",
            },
        )
        if not isinstance(data, dict) or not isinstance(data.get("vendor"), dict):
            raise GrantError("no_vendor")
        vendor = data["vendor"].get("vendor")
        device_key = data.get("public_key")
        proof = data.get("sign")
        if type(vendor) is not int or vendor != 4:
            raise GrantError("vendor_not_cs2")
        if not isinstance(device_key, str) or not re.fullmatch(
            "[0-9a-fA-F]{64}", device_key
        ):
            raise GrantError("invalid_device_key")
        if not isinstance(proof, str) or not re.fullmatch("[!-~]{1,4096}", proof):
            raise GrantError("invalid_proof")
        return Permission(
            camera,
            region,
            client_public,
            bytes.fromhex(device_key),
            vendor,
            proof.encode("ascii"),
            self.expires,
        )
