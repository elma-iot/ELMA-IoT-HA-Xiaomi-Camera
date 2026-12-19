"""Local miIO greeting round-trip time."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime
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
    """Register a response-time sensor sharing the connectivity probe."""
    async_add_entities(ElmaLatency.for_entry(entry))


class ElmaLatency(ElmaEntity, SensorEntity):
    """Measure probe response time independently of any video playback."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "latency"

    @property
    def available(self) -> bool:
        """Suppress stale and missing samples."""
        return super().available and self.coordinator.data is not None

    @property
    def native_value(self) -> float | None:
        """Return the most recent valid round-trip time in milliseconds."""
        sample = self.coordinator.data
        return sample.latency_ms if sample is not None and self.available else None
