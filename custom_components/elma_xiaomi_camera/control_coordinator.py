"""One optional set of cloud properties for each owner-selected camera."""

import asyncio
import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import DOMAIN
from .entity import camera_device
from .plate_profiles import AUTO_MOVEMENT
from .wire.controls import (
    CONTROL_MODELS,
    CameraControls,
    Property,
    PropertyError,
    Value,
)
from .wire.session import SessionError

PLATFORMS = (Platform.SWITCH, Platform.SELECT, Platform.NUMBER, Platform.BUTTON)
_LOGGER = logging.getLogger(__name__)
_ERRORS = (PropertyError, SessionError, OSError)


class ControlCoordinator(DataUpdateCoordinator[dict[str, Value]]):
    """Separate property availability from both LAN diagnostics and video."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, cam) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} properties",
            config_entry=entry,
            update_interval=timedelta(minutes=5),
            always_update=False,
        )
        self.client = CameraControls(
            entry.runtime_data.service, cam.peer.did, cam.peer.model
        )
        self.identity = cam.identity
        self._cam = cam
        self.next_vehicle_light = 0.0
        self._entry = entry
        self.pending_view_changes = 0
        self.preparing_view = False
        self.next_view_refresh = 0.0
        # Keep a temporary exposure exclusive across preflight, capture and
        # restoration. CameraControls serializes only individual requests.
        self.settings_lock = asyncio.Lock()
        self.light_owner = None
        self.light_uncertain = False
        self.light_shutdown = False
        self.light_idle = asyncio.Event()
        self.light_idle.set()
        self.device = camera_device(cam)

    async def _async_update_data(self) -> dict[str, Value]:
        try:
            async with self.settings_lock, asyncio.timeout(35):
                return await self.client.refresh()
        except _ERRORS:
            raise UpdateFailed("Camera property read failed") from None

    async def async_set(self, prop: Property, value: Value) -> None:
        """Verify every write by reading the camera setting back."""
        if self.light_owner is not None:
            raise HomeAssistantError(
                "Wait for vehicle lighting verification to finish."
            )
        monitored = self._entry.options.get("plate_monitoring", {})
        registry = getattr(getattr(self, "_cam", None), "plates", None)
        if (
            value is True
            and prop.name in AUTO_MOVEMENT
            and (
                (isinstance(monitored, dict) and self.identity in monitored)
                or getattr(registry, "slots", None)
            )
        ):
            raise HomeAssistantError(
                "Turn off Vehicle arrivals and remove registered vehicles for this camera before enabling automatic tracking."
            )
        if (
            not self.last_update_success
            or not self.data_or_none
            or prop.name not in self.data
            or not prop.accepts(value)
        ):
            raise HomeAssistantError("Camera setting unavailable or invalid")
        affects_view = prop.name in AUTO_MOVEMENT or prop.name == "camera_enabled"
        if affects_view and self.preparing_view:
            raise HomeAssistantError("Fixed view setup is still in progress.")
        if affects_view:
            self.pending_view_changes += 1
            self.async_update_listeners()
        try:
            async with asyncio.timeout(28), self.settings_lock:
                verified = await self.client.set_property(prop.name, value)
        except (*_ERRORS, asyncio.CancelledError) as exc:
            # A timeout might have occurred after delivery. Never repeat a write.
            self.data = {k: v for k, v in self.data.items() if k != prop.name}
            self.async_update_listeners()
            if isinstance(exc, asyncio.CancelledError):
                raise
            raise HomeAssistantError(
                "Camera setting change could not be confirmed. Refresh before retrying."
            ) from None
        finally:
            if affects_view:
                self.pending_view_changes -= 1
        self.async_set_updated_data(verified)

    async def async_prepare_fixed_view(self, authorize) -> bool:
        """One confirmed preparation. Do not switch on a camera or restore movement."""
        if (
            self.light_owner is not None
            or self.preparing_view
            or self.pending_view_changes
            or not self.last_update_success
            or not self.data_or_none
            or not authorize()
        ):
            return False
        self.preparing_view = True
        verified = None
        self.async_update_listeners()
        try:
            async with asyncio.timeout(35), self.settings_lock:
                verified = await self.client.prepare_fixed_view(authorize)
        except (*_ERRORS, asyncio.CancelledError) as exc:
            # A write may have landed before a timeout. Discard old movement
            # readings rather than allowing stale evidence to start monitoring.
            self.data = {
                key: value
                for key, value in (self.data_or_none or {}).items()
                if key not in AUTO_MOVEMENT
            }
            if isinstance(exc, asyncio.CancelledError):
                raise
            return False
        finally:
            self.preparing_view = False
            if verified is None:
                self.async_update_listeners()
        self.async_set_updated_data(verified)
        return True


async def async_create(
    hass: HomeAssistant, entry: ConfigEntry, cam
) -> ControlCoordinator | None:
    """A slow or unsupported cloud property service must never delay video setup."""
    if cam.peer.model not in CONTROL_MODELS:
        return None
    coordinator = ControlCoordinator(hass, entry, cam)
    entry.async_create_background_task(
        hass, coordinator.async_refresh(), f"{DOMAIN} initial property read"
    )
    return coordinator


class ControlEntity(CoordinatorEntity[ControlCoordinator]):
    """Share the camera's registry entry without exposing its numeric cloud ID."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_has_entity_name = True

    def __init__(self, coordinator: ControlCoordinator, prop: Property):
        super().__init__(coordinator)
        self.prop = prop
        self._attr_unique_id = f"{coordinator.identity}_{prop.name}"
        self._attr_device_info = coordinator.device
        self._attr_translation_key = prop.name

    @property
    def available(self) -> bool:
        return super().available and self.prop.name in (
            self.coordinator.data_or_none or {}
        )

    @property
    def current(self) -> Value | None:
        return self.coordinator.data.get(self.prop.name) if self.available else None


@callback
def async_discover(
    entry: ConfigEntry,
    platform: Platform,
    factory: type[ControlEntity],
    add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Discover each setting once, even when the first read was unsuccessful."""

    def listen(coordinator: ControlCoordinator) -> None:
        properties = [
            p for p in coordinator.client.properties if p.platform == platform.value
        ]
        added: set[str] = set()

        @callback
        def add_verified() -> None:
            if not coordinator.last_update_success or not coordinator.data_or_none:
                return
            fresh = [
                factory(coordinator, prop)
                for prop in properties
                if prop.name in coordinator.data and prop.name not in added
            ]
            if fresh:
                added.update(item.prop.name for item in fresh)
                add_entities(fresh)

        entry.async_on_unload(coordinator.async_add_listener(add_verified))
        add_verified()

    for cam in getattr(entry.runtime_data, "cameras", ()):
        if cam.controls is not None:
            listen(cam.controls)
