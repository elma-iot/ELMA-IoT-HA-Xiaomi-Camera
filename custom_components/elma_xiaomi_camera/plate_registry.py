"""Private camera-bound plate registrations and visual vehicle references."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

from homeassistant.helpers.storage import Store

from . import plate_profiles, plate_store
from .const import DOMAIN
from .models import MODEL_700SA
from .plate_text import EnrollmentIssue, normalize

SLOTS = tuple(f"vehicle_{i}" for i in range(1, 21))
_LOCKS = DOMAIN + ".plate_registry_locks"
_STORAGE = "Cannot verify the private vehicle registry. Check storage and reload the integration."
_CHANGED = "Camera or permissions changed. Select the camera again."
_LIVE = "Start a live preview with the vehicle in view before registering."
PLATE_HINT = (
    "Use 5 to 8 Latin letters or digits, including at least one digit. "
    "Spaces and hyphens are optional."
)


class RegistryError(ValueError):
    """Only constant, non-sensitive messages are safe for the setup panel."""

    def __init__(self, hint):
        self.hint = hint
        super().__init__(hint)


@dataclass(slots=True, repr=False)
class _Registry:
    hass: object
    identity: str
    presence: object
    active: bool = False
    slots: dict = field(default_factory=dict)
    references: dict = field(default_factory=dict)
    region: list = field(default_factory=lambda: [0, 0, 1, 1])

    def record(self):
        if not self.slots:
            return None
        return {
            "identity": self.identity,
            "slots": self.slots,
            "references": self.references,
            "region": self.region,
        }

    def replace(self, data):
        self.slots = data["slots"] if data else {}
        self.references = data["references"] if data else {}
        self.region = data["region"] if data else [0, 0, 1, 1]


def _current(cam):
    reg = getattr(cam, "plates", None)
    if reg and not reg.active:
        raise RegistryError(_STORAGE)
    if not reg or cam.identity != reg.identity or cam.peer.model != MODEL_700SA:
        raise RegistryError(_CHANGED)
    return reg


def status(cam):
    """An administrator may inspect plate text. Never return reference data."""
    reg = _current(cam)
    available = bool(reg.presence.available and reg.slots)
    return {
        "slots": dict(reg.slots),
        "spotlight": [
            key for key in SLOTS if reg.references.get(key, {}).get("spotlight") is True
        ],
        "detected": [
            key for key in SLOTS if key in reg.slots and key in reg.presence.detected
        ]
        if available
        else [],
        "region": list(reg.region),
        "available": available,
    }


@asynccontextmanager
async def _locked(hass, identity):
    if type(identity) is not str or not re.fullmatch("[a-f0-9]{64}", identity):
        raise RegistryError(_STORAGE)
    locks = hass.data.setdefault(_LOCKS, {})
    async with locks.setdefault(identity, asyncio.Lock()):
        yield Store(
            hass,
            1,
            f"{DOMAIN}.registrations.{identity}",
            private=True,
            atomic_writes=True,
            serialize_in_event_loop=False,
        )


def _validated(record, identity):
    """Detach and validate the complete record, including persisted references."""
    from .plate_vehicle import validate_reference

    encoded = json.dumps(record, allow_nan=False, separators=(",", ":"))
    if len(encoded) > plate_profiles.LIMIT:
        raise ValueError
    clean = json.loads(encoded)
    if (
        type(clean) is not dict
        or set(clean) != {"identity", "region", "slots", "references"}
        or clean["identity"] != identity
    ):
        raise ValueError
    plate_profiles._box(clean["region"])
    slots = clean["slots"]
    refs = clean["references"]
    if (
        type(slots) is not dict
        or type(refs) is not dict
        or not slots
        or set(slots) != set(refs)
        or not set(slots).issubset(SLOTS)
    ):
        raise ValueError
    for slot, text in slots.items():
        if type(text) is not str or normalize(text) != text:
            raise ValueError
        validate_reference(refs[slot])
        if len(refs[slot]["shape"]["w"]) != len(text):
            raise ValueError
    if len(set(slots.values())) != len(slots):
        raise ValueError
    return clean


async def _read(hass, store, identity):
    if not await hass.async_add_executor_job(plate_store._present, store.path):
        return None
    return await hass.async_add_executor_job(
        _validated, await store.async_load(), identity
    )


async def async_setup(hass, entry, cam):
    """Load independently of the calibration workflow. Never start video here."""
    if cam.peer.model != MODEL_700SA:
        return
    from .plate_presence import Presence

    reg = cam.plates = _Registry(hass, cam.identity, Presence(hass, entry, cam))
    try:
        async with _locked(hass, reg.identity) as store:
            reg.replace(await _read(hass, store, reg.identity))
            reg.active = True
    except Exception:  # noqa: BLE001 - invalid storage must not expose data or disable cameras
        reg.active = False


async def async_forget(hass, identity):
    """Remove even invalid records when a camera leaves the integration."""
    try:
        async with _locked(hass, identity) as store:
            await plate_store._write(hass, store, None)
    except Exception:  # noqa: BLE001 - do not propagate storage details
        raise RegistryError(_STORAGE) from None


def _disable(reg):
    reg.active = False
    reg.replace(None)
    reg.presence.changed()


async def _save(reg, store, record):
    """Keep runtime state consistent with verified disk contents, including cancellation."""
    try:
        await plate_store._write(reg.hass, store, record)
    except (Exception, asyncio.CancelledError):
        _disable(reg)
        raise
    if reg.active:
        reg.replace(record)
        reg.presence.changed()


@asynccontextmanager
async def _edit(cam, slot, authorize):
    reg = _current(cam)
    if slot not in SLOTS:
        raise RegistryError("Select a vehicle slot.")

    def authorized():
        return (
            reg.active
            and cam.plates is reg
            and cam.identity == reg.identity
            and cam.peer.model == MODEL_700SA
            and authorize() is True
        )

    try:
        async with (
            plate_store.edit_guard(reg.hass, reg.identity),
            _locked(reg.hass, reg.identity) as store,
        ):
            if not authorized():
                raise RegistryError(_CHANGED)
            try:
                if await _read(reg.hass, store, reg.identity) != reg.record():
                    raise ValueError
            except Exception:  # noqa: BLE001 - never overwrite a changed or damaged registry
                _disable(reg)
                raise RegistryError(_STORAGE) from None
            if not authorized():
                raise RegistryError(_CHANGED)
            yield reg, store, authorized
    except RegistryError:
        raise
    except Exception:  # noqa: BLE001 - prevent raw media and storage errors in API responses
        raise RegistryError(
            "Registration busy or unavailable. Check storage and try again."
        ) from None


def _check_light_settings(cam):
    """Light assistance requires an already fixed view and verified light settings."""
    controls = getattr(cam, "controls", None)
    if getattr(controls, "light_uncertain", False):
        raise EnrollmentIssue("restore")
    if (
        not plate_profiles.fixed_view(cam)
        or getattr(controls, "light_shutdown", False)
        or getattr(controls, "identity", None) != cam.identity
        or controls.data.get("fill_light_enabled") is not False
        or type(controls.data.get("night_mode")) is not int
        or controls.data["night_mode"] != 0
        or type(controls.data.get("fill_light_brightness")) is not int
        or not 0 < controls.data["fill_light_brightness"] <= 100
    ):
        raise EnrollmentIssue("lighting")


async def async_register(
    cam, vehicle, plate, box, authorize, *, preview, spotlight=False, create_only=False
):
    """Enroll a matching vehicle before any fixed-view settings are changed."""
    if type(create_only) is not bool:
        raise RegistryError("Invalid registration request.")
    if type(spotlight) is not bool:
        raise RegistryError("Choose whether to allow spotlight assistance.")
    try:
        text = normalize(plate)
    except (TypeError, ValueError):
        raise RegistryError(PLATE_HINT) from None
    try:
        region = list(plate_profiles._box(box))
    except ValueError:
        raise RegistryError("Select a valid search area.") from None
    async with _edit(cam, vehicle, authorize) as (reg, store, authorized):
        # The proposed slot may have been claimed by a different preview session.
        # Check it under the same lock as the save, before any camera action.
        if create_only and vehicle in reg.slots:
            raise RegistryError(
                "This slot was just filled. Reopen the camera and choose an available slot."
            )
        if any(value == text and slot != vehicle for slot, value in reg.slots.items()):
            raise RegistryError("This plate is already registered in another slot.")
        if preview is None or preview.closed:
            raise RegistryError(_LIVE)
        last = None
        try:
            if spotlight:
                from .plate_dual import async_enroll

                _check_light_settings(cam)
                reference, last = await async_enroll(
                    cam, preview, region, text, authorized, alias=vehicle
                )
            else:
                reference = await preview.async_reference(region, text)
            if (
                not isinstance(reference, dict)
                or reference.get("spotlight", False) is not spotlight
            ):
                raise ValueError
            record = await reg.hass.async_add_executor_job(
                _validated,
                {
                    "identity": reg.identity,
                    "slots": {**reg.slots, vehicle: text},
                    "references": {**reg.references, vehicle: reference},
                    "region": region,
                },
                reg.identity,
            )
            if spotlight:
                _check_light_settings(cam)
        except EnrollmentIssue as exc:
            raise RegistryError(str(exc)) from None
        except ValueError:
            raise RegistryError(
                "Could not verify the plate and vehicle. Check the live view, plate text and lighting."
            ) from None
        if not authorized():
            raise RegistryError(_CHANGED)
        if (
            not spotlight and not await plate_profiles.async_prepare(cam, authorized)
        ) or not plate_profiles.fixed_view(cam):
            raise RegistryError(
                "Fixed view was not confirmed. Check camera tracking and try again."
            )
        if not authorized():
            raise RegistryError(_CHANGED)
        await _save(reg, store, record)
        if spotlight and last is not None and reg.active:
            reg.presence.inhibit_light(vehicle, last)


async def async_disable_spotlight(cam, vehicle, plate, authorize):
    """Revoke future light checks without replacing a verified vehicle reference."""
    try:
        text = normalize(plate)
    except (TypeError, ValueError):
        raise RegistryError(PLATE_HINT) from None
    async with _edit(cam, vehicle, authorize) as (reg, store, authorized):
        if reg.slots.get(vehicle) != text:
            raise RegistryError("Vehicle changed. Reopen the camera and try again.")
        reference = dict(reg.references[vehicle])
        if reference.pop("spotlight", None) is not True:
            return
        record = {
            **reg.record(),
            "references": {**reg.references, vehicle: reference},
        }
        if not authorized():
            raise RegistryError(_CHANGED)
        await _save(reg, store, record)


async def async_unregister(cam, vehicle, authorize):
    """Stop recognizing the selected slot and discard its private reference."""
    async with _edit(cam, vehicle, authorize) as (reg, store, authorized):
        if vehicle not in reg.slots:
            raise RegistryError("This slot is already empty.")
        slots = dict(reg.slots)
        references = dict(reg.references)
        del slots[vehicle], references[vehicle]
        record = (
            {
                "identity": reg.identity,
                "slots": slots,
                "references": references,
                "region": reg.region,
            }
            if slots
            else None
        )
        if not authorized():
            raise RegistryError(_CHANGED)
        await _save(reg, store, record)
