"""Renew only this integration's session for one selected camera."""

from homeassistant.components.button import ButtonEntity

from .entity import camera_device

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    entities = [
        ReconnectStream(cam)
        for cam in getattr(entry.runtime_data, "cameras", ())
        if cam.hub is not None
    ]
    if entities:
        async_add_entities(entities)


class ReconnectStream(ButtonEntity):
    """Ask the shared source to reconnect without rebooting the physical camera."""

    _attr_has_entity_name = True
    _attr_translation_key = "reconnect"
    _attr_should_poll = False
    _attr_icon = "mdi:refresh"

    def __init__(self, cam):
        self._hub = cam.hub
        self._attr_unique_id = f"{cam.identity}_reconnect"
        self._attr_device_info = camera_device(cam)

    async def async_press(self) -> None:
        self._hub.reconnect()
