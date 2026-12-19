"""Reachability of the enrolled miIO peer."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import ElmaConfigEntry
from .entity import ElmaEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ElmaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Register one diagnostic per enrolled camera."""
    async_add_entities(ElmaConnectivity.for_entry(entry))


class ElmaConnectivity(ElmaEntity, BinarySensorEntity):
    """A device is reachable when its greeting matches the enrolled identity."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_translation_key = "connectivity"

    @property
    def is_on(self) -> bool:
        """Report failed probes as disconnected so recovery can be automated."""
        return self.coordinator.data is not None
