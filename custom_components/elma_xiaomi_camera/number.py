"""Bounded integer settings for the selected camera model."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE, Platform, UnitOfTime
from homeassistant.exceptions import ServiceValidationError

from .control_coordinator import ControlEntity, async_discover

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_discover(entry, Platform.NUMBER, CameraNumber, async_add_entities)


class CameraNumber(ControlEntity, NumberEntity):
    """Use text entry to avoid issuing a series of changes while dragging."""

    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def __init__(self, coordinator, prop):
        super().__init__(coordinator, prop)
        self._attr_native_min_value = prop.minimum
        self._attr_native_max_value = prop.maximum
        self._attr_native_unit_of_measurement = (
            UnitOfTime.MINUTES if prop.name.endswith("_minutes") else PERCENTAGE
        )

    @property
    def native_value(self) -> int | None:
        value = self.current
        return value if type(value) is int else None

    async def async_set_native_value(self, value: float) -> None:
        if (
            type(value) not in (int, float)
            or not self.prop.minimum <= value <= self.prop.maximum
            or value != int(value)
        ):
            raise ServiceValidationError("Invalid camera setting")
        await self.coordinator.async_set(self.prop, int(value))
