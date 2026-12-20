"""ELMA-IoT Xiaomi Camera. One owner login shared by selected devices."""

import asyncio
from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)

from . import (
    arrival_setup,
    auto_update,
    control_coordinator,
    enrollment,
    plate_light,
    plate_registry,
    plate_store,
)
from .account import AccountService, identity, restore
from .const import (
    DEFAULT_AUDIO,
    DEFAULT_FPS,
    DEFAULT_PLAYBACK,
    DEFAULT_QUALITY,
    DOMAIN,
    MODEL_PROFILES,
    VERIFIED_PROFILES,
)
from .coordinator import ElmaCoordinator
from .intercom import setup_talk
from .models import MODEL_700SA
from .overlay import async_register_overlay
from .storage import SessionStore, StorageError
from .wire.consumer import Peer
from .wire.hub import Hub

_DIAGNOSTICS = (Platform.BINARY_SENSOR, Platform.SENSOR)
_PLATFORMS = (
    *_DIAGNOSTICS,
    Platform.CAMERA,
    Platform.EVENT,
    *control_coordinator.PLATFORMS,
    Platform.SIREN,
)


@dataclass(slots=True, repr=False)
class CameraBinding:
    """Each physical device has its own identity, probe and live session."""

    identity: str
    host: str
    name: str
    peer: Peer
    hub: Hub
    coordinator: ElmaCoordinator
    controls: control_coordinator.ControlCoordinator | None = None
    siren: object | None = None
    speaker: object | None = None
    plates: object | None = None


@dataclass(slots=True, repr=False)
class AccountData:
    service: AccountService
    cameras: tuple[CameraBinding, ...]

    async def close(self, event=None):
        readers = []
        for cam in self.cameras:
            registry = getattr(cam, "plates", None)
            if registry:
                registry.active = False
                readers.append(registry.presence.async_close())
        await asyncio.gather(
            *readers,
            *(plate_light.async_shutdown(cam) for cam in self.cameras),
            *(
                cam.siren.async_shutdown()
                for cam in self.cameras
                if getattr(cam, "siren", None)
            ),
            return_exceptions=True,
        )
        self.service.close()
        await asyncio.gather(*(camera.hub.close() for camera in self.cameras))


async def async_setup(hass: HomeAssistant, config) -> bool:
    """Restore the local schedule once for all accounts."""
    await auto_update.setup(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Initialize without opening a stream or altering a camera setting."""
    if "account" not in entry.data:
        coordinator = ElmaCoordinator(hass, entry)
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, _DIAGNOSTICS)
        return True

    quality = entry.options.get("quality", DEFAULT_QUALITY)
    audio = entry.options.get("audio", DEFAULT_AUDIO)
    mode = entry.options.get("playback", DEFAULT_PLAYBACK)
    fps = entry.options.get("fps", DEFAULT_FPS)
    if (
        mode not in ("mjpeg", "hevc", "h264")
        or type(fps) is not int
        or not 1 <= fps <= 15
    ):
        raise ConfigEntryError("Invalid playback preferences")
    if (
        type(quality) is not int
        or quality not in VERIFIED_PROFILES
        or type(audio) is not bool
    ):
        raise ConfigEntryError("Invalid stream preferences")
    if entry.unique_id != entry.data["account"]:
        raise ConfigEntryError("Invalid account reference")
    try:
        store = SessionStore(hass, entry.unique_id)
        session, records = await store.load(entry.data["region"])
        entry.async_on_unload(session.close)
        # If power failed after saving an appended inventory but before Core
        # saved its registry, recover only a verified suffix for this account.
        if entry.options.get("auto_add") and len(records) > len(entry.data["cameras"]):
            keys = [identity(r["did"]) for r in records]
            prefix = list(entry.data["cameras"])
            occupied = set(entry.data.get("excluded", ()))
            for other in hass.config_entries.async_entries(DOMAIN):
                if other.entry_id != entry.entry_id:
                    occupied.update(other.data.get("cameras", ()))
                    if other.unique_id:
                        occupied.add(other.unique_id)
            if keys[: len(prefix)] == prefix and not occupied.intersection(
                keys[len(prefix) :]
            ):
                restore(records, session.region, keys)
                hass.config_entries.async_update_entry(
                    entry, data={**entry.data, "cameras": keys}
                )
        devices = restore(records, session.region, entry.data["cameras"])
        enrolled = await enrollment.refresh(hass, entry, session, records, store)
        if enrolled is not records:
            devices = restore(enrolled, session.region, entry.data["cameras"])
        service = AccountService(
            hass,
            entry,
            session,
            {peer.did for _, peer in devices},
            controls={
                peer.did: peer.model
                for _, peer in devices
                if peer.model in control_coordinator.CONTROL_MODELS
            },
        )
    except StorageError:
        raise ConfigEntryAuthFailed(
            "Sign in to the original Xiaomi account again"
        ) from None
    except OSError:
        raise ConfigEntryNotReady("Private session storage is unavailable") from None

    cameras = []
    for number, (host, peer) in enumerate(devices, start=1):
        key = identity(peer.did)
        cameras.append(
            CameraBinding(
                key,
                host,
                f"Camera {number}",
                peer,
                Hub(
                    host,
                    peer.did,
                    service,
                    model=peer.model,
                    quality=quality
                    if peer.model == MODEL_700SA
                    else MODEL_PROFILES[peer.model][0],
                    audio=audio and mode != "mjpeg",
                    require_view=True,
                ),
                ElmaCoordinator(hass, entry, identity=key, host=host),
            )
        )
    runtime = entry.runtime_data = AccountData(service, tuple(cameras))
    # Core runs entry callbacks on failed setup and successful unload. Both
    # DataUpdateCoordinator types also register their own shutdown callbacks.
    entry.async_on_unload(runtime.close)
    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, runtime.close)
    )
    await asyncio.gather(
        *(cam.coordinator.async_config_entry_first_refresh() for cam in cameras)
    )
    for cam in cameras:
        cam.controls = await control_coordinator.async_create(hass, entry, cam)
        if cam.peer.model == MODEL_700SA:
            await plate_registry.async_setup(hass, entry, cam)
    if entry.options.get("experimental_talk") or entry.options.get(
        "experimental_outdoor_talk"
    ):
        setup_talk(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, _PLATFORMS)
    for cam in cameras:
        if cam.plates and cam.plates.active and cam.plates.slots:
            cam.plates.presence.changed()
    arrival_setup.register(hass, entry)
    await async_register_overlay(hass, entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    platforms = _PLATFORMS if "account" in entry.data else _DIAGNOSTICS
    return await hass.config_entries.async_unload_platforms(entry, platforms)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Forget local access only when the account entry is actually removed."""
    if "account" in entry.data and entry.unique_id == entry.data["account"]:
        await SessionStore(hass, entry.unique_id).remove()
        for key in entry.data.get("cameras", ()):
            await plate_store.async_forget(hass, key)
            await plate_registry.async_forget(hass, key)
        await auto_update.remove(hass, entry)
