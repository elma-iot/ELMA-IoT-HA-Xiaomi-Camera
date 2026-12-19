"""Verified enumerated settings, including night vision and recording mode."""

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.exceptions import ServiceValidationError

from .const import MODEL_PROFILES
from .control_coordinator import ControlEntity, async_discover
from .entity import camera_device

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_discover(entry, Platform.SELECT, CameraSelect, async_add_entities)
    quality = []
    for cam in getattr(entry.runtime_data, "cameras", ()):
        profiles = MODEL_PROFILES.get(cam.peer.model, ())
        if (
            cam.hub is not None
            and len(profiles) >= 2
            and type(cam.hub.quality) is int
            and cam.hub.quality in profiles
        ):
            quality.append(StreamQuality(cam, profiles))
    if quality:
        async_add_entities(quality)


class StreamQuality(SelectEntity):
    """Change this camera's live source until the integration is reloaded."""

    _attr_has_entity_name = True
    _attr_translation_key = "stream_quality"
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, cam, profiles: tuple[int, ...]):
        self._hub = cam.hub
        self._profiles = {f"profile_{quality}": quality for quality in profiles}
        self._attr_options = list(self._profiles)
        self._attr_unique_id = f"{cam.identity}_stream_quality"
        self._attr_device_info = camera_device(cam)

    @property
    def current_option(self) -> str | None:
        return next(
            (k for k, v in self._profiles.items() if v == self._hub.quality), None
        )

    async def async_select_option(self, option: str) -> None:
        if option not in self._profiles:
            raise ServiceValidationError("Unknown camera profile")
        quality = self._profiles[option]
        if self._hub.quality != quality:
            self._hub.quality = quality
            self._hub.reconnect()
            self.async_write_ha_state()


class CameraSelect(ControlEntity, SelectEntity):
    """Map an exact HA option to an explicitly enumerated Xiaomi value."""

    def __init__(self, coordinator, prop):
        super().__init__(coordinator, prop)
        self._attr_options = list(prop.options)

    @property
    def current_option(self) -> str | None:
        value = self.current
        if type(value) is int and value in self.prop.values:
            return self.prop.options[self.prop.values.index(value)]
        return None

    async def async_select_option(self, option: str) -> None:
        if option not in self.prop.options:
            raise ServiceValidationError("Unknown camera option")
        value = self.prop.values[self.prop.options.index(option)]
        await self.coordinator.async_set(self.prop, value)
