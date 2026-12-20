"""Correlate a minimal, owner-only Xiaomi inventory with selected LAN addresses."""

import asyncio
import hashlib
import ipaddress
from dataclasses import dataclass
from pathlib import Path

from .const import MAX_CAMERAS
from .experiments import permitted
from .lan import ProbeError, validate_host
from .models import ACCOUNT_MODELS
from .storage import StorageError
from .wire.binding import LocalSelection, _mac, selected_id
from .wire.cloud import CloudError, Service
from .wire.consumer import Peer, select_peer
from .wire.controls import AlarmDenied, uses_siren, valid_request
from .wire.reconcile import _evaluate, _homes, _number, _rows
from .wire.session import SessionError


def identity(did: str) -> str:
    """Keep legacy device identifiers stable across camera address changes."""
    number = int(did)
    if not 0 < number < 0xFFFFFFFF or str(number) != did:
        raise ValueError
    return hashlib.sha256(b"elma-miio-v1\0" + number.to_bytes(4, "big")).hexdigest()


@dataclass(slots=True, frozen=True, repr=False)
class Candidate:
    """Discard account inventory, rooms, other devices and unneeded metadata."""

    peer: Peer
    host: str | None
    mac: bytes | None


def _candidates(page):
    records = page.get("list")
    if records is None:
        return []
    if type(records) is not list or len(records) > 1024:
        raise CloudError("inventory", "invalid_list")
    pins = []
    for row in records:
        if type(row) is not dict or row.get("model") not in ACCOUNT_MODELS:
            continue
        did = _number(row.get("did"))
        if not did or int(did) >= 0xFFFFFFFF:
            continue
        try:
            host = validate_host(row.get("localip"))
        except ProbeError:
            host = ""
        mac = _mac(row.get("mac"))
        if host or mac:
            # Only an inventory projection for owner reconciliation. No address
            # is trusted or contacted until selected and independently bound.
            pins.append(LocalSelection(host, did, mac or b"", 0))
    return pins


def _owned(service: Service, pages: dict, memberships: dict) -> dict[str, Candidate]:
    """Evaluate all evidence for each device, including contrary owner records."""
    pins = {}
    for page in pages.values():
        for pin in _candidates(page):
            if prior := pins.get(pin.did):
                host = prior.host or pin.host
                if prior.host and pin.host and prior.host != pin.host:
                    # Disputed addresses require a manual IP and LAN MAC match.
                    host = ""
                pin = LocalSelection(host, pin.did, prior.mac or pin.mac, 0)
            pins[pin.did] = pin

    # Recheck both lists for each DID, including records with no IP or MAC
    # that would not be usable for discovery on their own.
    sources = [
        _rows(page, pins.values(), lambda *args, **kwargs: None, source)
        for source, page in pages.items()
    ]
    homes = _homes(memberships, pins.values(), service._owner)
    candidates = {}
    for pin in pins.values():
        rows = [items[pin.did] for items in sources if pin.did in items]
        peer, reason, _ = _evaluate(
            pin, rows, service._owner, homes[pin.did], service.region
        )
        if peer and reason == "owner_match" and (pin.host or pin.mac):
            candidates[pin.did] = Candidate(peer, pin.host or None, pin.mac or None)
    return candidates


async def discover(service: Service, *, refresh=False) -> dict[str, Candidate]:
    """Reconcile both inventory sources on reload and for small first pages."""
    pages = {"inventory": await service.inventory()}
    memberships = await service.homes()
    candidates = _owned(service, pages, memberships)
    if refresh or len(candidates) < 6 or pages["inventory"].get("has_more") is True:
        pages["devices"] = await service.devices()
        candidates = _owned(service, pages, memberships)
    return candidates


def _arp_mac(host: str) -> bytes | None:
    """Read the selected neighbor only. A missing or ambiguous entry fails closed."""
    addresses = []
    try:
        with Path("/proc/net/arp").open("r", encoding="ascii") as table:
            for row in table:
                fields = row.split()
                if len(fields) == 6 and fields[0] == host and int(fields[2], 16) & 2:
                    addresses.append(_mac(fields[3]))
    except (ValueError, OSError):
        return None
    return addresses[0] if len(addresses) == 1 else None


def addresses(values) -> list[str]:
    if type(values) is not list or not 1 <= len(values) <= MAX_CAMERAS:
        raise ProbeError
    result = [validate_host(value) for value in values]
    if len(set(result)) != len(result):
        raise ProbeError
    return result


def choices(candidates: dict[str, Candidate]) -> list[str]:
    hosts = {candidate.host for candidate in candidates.values() if candidate.host}
    return sorted(hosts, key=ipaddress.IPv4Address)


async def bind(hass, candidates: dict[str, Candidate], hosts: list[str]) -> list[dict]:
    """Never send to an inventory address without a user's explicit selection."""

    async def check(host):
        did = await selected_id(host)
        device = candidates.get(did)
        if not device or any(
            other.peer.did != did and other.host == host
            for other in candidates.values()
        ):
            raise SessionError
        if device.host != host and (
            not device.mac
            or await hass.async_add_executor_job(_arp_mac, host) != device.mac
        ):
            raise SessionError
        return {
            "did": did,
            "host": host,
            "model": device.peer.model,
            "fw_version": device.peer.firmware,
        }

    selected = await asyncio.gather(*(check(host) for host in addresses(hosts)))
    if len({row["did"] for row in selected}) != len(selected):
        raise SessionError
    return selected


def restore(records, region, expected) -> list[tuple[str, Peer]]:
    """Recheck the exact set and ordering enrolled by the config flow."""
    try:
        hosts = addresses([item["host"] for item in records])
        devices = []
        for row, host in zip(records, hosts, strict=True):
            peer = select_peer(
                {"list": [dict(row, localip=host)]}, region, row["did"], host
            )
            if peer.model not in ACCOUNT_MODELS:
                raise StorageError
            devices.append((host, peer))
        identities = [identity(peer.did) for _, peer in devices]
        if identities != list(expected) or len(set(identities)) != len(identities):
            raise StorageError
        return devices
    except (ProbeError, SessionError, TypeError, ValueError, KeyError):
        raise StorageError from None


def auth_expired(exc) -> bool:
    if isinstance(exc, CloudError) and exc.category == "session":
        return True
    return isinstance(exc, CloudError) and exc.reason in {
        "expired",
        "http_401",
        "api_401",
        "session",
        "invalid_session",
    }


class _AlarmPermissionDenied(AlarmDenied, SessionError):
    """Local permission failure, before a cloud activation is dispatched."""


class AccountService:
    """Request a single HA reauthentication flow on explicit session rejection."""

    def __init__(
        self,
        hass,
        entry,
        service: Service,
        allowed: set[str],
        *,
        controls: dict[str, str] | None = None,
    ):
        self._hass = hass
        self._entry = entry
        self._service = service
        self._allowed = frozenset(allowed)
        self._controls = {
            did: model
            for did, model in (controls or {}).items()
            if did in self._allowed
        }
        self.region = service.region
        self._property_slots = asyncio.Semaphore(3)
        self._alarm_devices = frozenset(
            did
            for did, model in self._controls.items()
            if permitted(entry, identity(did), model, "siren")
        )
        self.expired = False
        self._closed = False

    def close(self):
        self._closed = True
        self._service.close()

    async def _request(self, method, *args, **kwargs):
        if self.expired or self._closed:
            raise CloudError("service", "expired")
        try:
            return await method(*args, **kwargs)
        except CloudError as exc:
            if not self._closed and not self.expired and auth_expired(exc):
                self.expired = True
                self._entry.async_start_reauth(self._hass)
            raise

    async def call(self, url, fields):
        if fields.get("did") not in self._allowed:
            raise SessionError
        return await self._request(self._service.call, url, fields)

    async def miot(self, stage: str, fields: dict, *, recall=False) -> list[dict]:
        params = fields.get("params") if type(fields) is dict else None
        if type(params) is not list or not params or type(params[0]) is not dict:
            raise SessionError
        did = params[0].get("did")
        model = self._controls.get(did) if type(did) is str else None
        # Model-specific validation requires every row to address the same DID.
        if model is None or not valid_request(
            stage, fields, model=model, allow_favorite=recall is True
        ):
            raise SessionError
        alarm = uses_siren(fields)
        # Revoking opt-in must not block the matching OFF and readback
        # while HA unloads a previously authorized runtime.
        if alarm and (
            did not in self._alarm_devices
            or (
                params[0].get("value") is True
                and not permitted(self._entry, identity(did), model, "siren")
            )
        ):
            raise _AlarmPermissionDenied
        if recall is True and (
            stage != "set_properties"
            or (params[0]["siid"], params[0]["piid"]) != (9, 2)
            or self._property_slots.locked()
            or not permitted(self._entry, identity(did), model, "presets")
        ):
            raise SessionError
        # Each alarm has its own lock. Keep the time-sensitive pair out of
        # the polling queue so neither start nor stop waits behind a refresh.
        if alarm and stage == "set_properties":
            return await self._request(self._service.miot, stage, fields)
        async with self._property_slots:
            if recall is True:
                return await self._request(
                    self._service.miot, stage, fields, allow_favorite=True
                )
            return await self._request(self._service.miot, stage, fields)
