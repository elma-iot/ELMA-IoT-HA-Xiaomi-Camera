"""Camera reachability and opt-in local vehicle presence."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import ElmaConfigEntry
from .entity import ElmaEntity, camera_device
from .plate_registry import SLOTS

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ElmaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Discover optional vehicle sensors as soon as the owner registers them."""
    async_add_entities(ElmaConnectivity.for_entry(entry))
    for cam in getattr(entry.runtime_data, "cameras", ()):
        if getattr(getattr(cam, "plates", None), "presence", None) is not None:
            _discover_vehicles(hass, entry, cam, async_add_entities)


def _discover_vehicles(hass, entry, cam, add_entities):
    known = set()

    @callback
    def sync():
        if not cam.plates.active:
            # A storage error is not approval to delete a registered sensor.
            return
        current = set(SLOTS).intersection(cam.plates.slots)
        if current == known:
            return
        for slot in known - current:
            registry = er.async_get(hass)
            entity_id = registry.async_get_entity_id(
                "binary_sensor", DOMAIN, f"{cam.identity}_{slot}_detected"
            )
            if (
                entity_id
                and (row := registry.async_get(entity_id))
                and row.config_entry_id == entry.entry_id
            ):
                # Core handles disabled and renamed entities as well as live ones.
                registry.async_remove(entity_id)
        new_slots = current - known
        fresh = [VehicleDetected(cam, slot) for slot in SLOTS if slot in new_slots]
        known.clear()
        known.update(current)
        if fresh:
            add_entities(fresh)

    entry.async_on_unload(cam.plates.presence.async_add_listener(sync))
    sync()


class VehicleDetected(BinarySensorEntity):
    """A stable numbered slot. Never expose a plate in registry or state data."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:car"

    def __init__(self, cam, slot):
        self._plates = cam.plates
        self._slot = slot
        self._attr_unique_id = f"{cam.identity}_{slot}_detected"
        self._attr_device_info = camera_device(cam)
        self._attr_name = f"Vehicle {slot[8:]} detected"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.async_on_remove(self._plates.presence.async_add_listener(self._refresh))

    @callback
    def _refresh(self):
        if self.hass and (not self._plates.active or self._slot in self._plates.slots):
            self.async_write_ha_state()

    @property
    def available(self):
        return (
            self._plates.active
            and self._slot in self._plates.slots
            and self._plates.presence.available
        )

    @property
    def is_on(self):
        return self._slot in self._plates.presence.detected


class ElmaConnectivity(ElmaEntity, BinarySensorEntity):
    """A device is reachable when its greeting matches the enrolled identity."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "connectivity"

    @property
    def is_on(self) -> bool:
        """Report failed probes as disconnected so recovery can be automated."""
        return self.coordinator.data is not None
