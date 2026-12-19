"""Owner-operated Xiaomi camera switches with confirmed state."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import Platform

from .control_coordinator import ControlEntity, async_discover

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_discover(entry, Platform.SWITCH, CameraSwitch, async_add_entities)


class CameraSwitch(ControlEntity, SwitchEntity):
    """One readable boolean property on the selected camera."""

    @property
    def is_on(self) -> bool | None:
        state = self.current
        return state if type(state) is bool else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set(self.prop, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set(self.prop, False)
