"""Reconnect, plus opt-in controls that require a current live viewer."""

import asyncio

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from . import presets
from .entity import camera_device
from .experiments import ZOOM_LEVELS, enabled, zoom_key
from .models import MODEL_700SA
from .wire.controls import PropertyError
from .wire.miss import MissError
from .wire.session import SessionError

PARALLEL_UPDATES = 0
_SWAP_PAN = {"left": "right", "right": "left"}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    entities = [
        ReconnectStream(cam)
        for cam in getattr(entry.runtime_data, "cameras", ())
        if cam.hub is not None
    ]
    if entities:
        async_add_entities(entities)
    extra = []
    for cam in getattr(entry.runtime_data, "cameras", ()):
        if cam.hub is None:
            continue
        if enabled(entry, cam, "motion"):
            for direction in ("left", "right", "up", "down", "stop"):
                extra.append(Movement(entry, cam, direction))
            if cam.peer.model == MODEL_700SA:
                for level in ZOOM_LEVELS:
                    extra.append(Movement(entry, cam, "zoom", level))
        if enabled(entry, cam, "presets"):
            entry.async_create_background_task(
                hass,
                _add_presets(entry, cam, async_add_entities),
                "ELMA saved point check",
            )
    if extra:
        async_add_entities(extra)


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


async def _add_presets(entry, cam, add):
    try:
        async with asyncio.timeout(12):
            slots = await presets.discover(entry.runtime_data.service, cam.peer)
    except (OSError, PropertyError, SessionError):
        return
    if slots and enabled(entry, cam, "presets"):
        add([Movement(entry, cam, "preset", n, fp) for n, fp in sorted(slots.items())])


class Movement(ButtonEntity):
    """One bounded gesture per click. A stop is never queued behind a nudge."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry, cam, action, value=None, fingerprint=None):
        self._entry, self._cam = entry, cam
        self._action, self._value = action, value
        self._fingerprint = fingerprint
        if action == "zoom":
            key = zoom_key(value)
        elif action == "preset":
            key = f"preset_{value}"
        else:
            key = f"ptz_{action}"
        self._attr_unique_id = f"{cam.identity}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = camera_device(cam)
        self._attr_icon = {
            "stop": "mdi:stop-circle-outline",
            "zoom": "mdi:magnify",
            "preset": "mdi:map-marker",
        }.get(action, f"mdi:arrow-{action}")

    async def async_press(self):
        cam = self._cam
        feature = "presets" if self._action == "preset" else "motion"
        if not enabled(self._entry, cam, feature):
            raise HomeAssistantError("Camera control is disabled")
        try:
            if self._action == "stop":
                await cam.hub.control_session(stop=True).stop_motion(cam.peer.model)
                return
            async with cam.hub.control() as stream:
                if self._action == "preset":
                    async with asyncio.timeout(20):
                        await presets.recall(
                            self._entry.runtime_data.service,
                            cam,
                            stream,
                            self._value,
                            self._fingerprint,
                        )
                elif self._action == "zoom":
                    await stream.zoom(cam.peer.model, self._value)
                else:
                    direction = self._action
                    # Arrows, gestures and HA actions converge here. The old
                    # reverse_pan selection now matches the default, so never
                    # apply it a second time when upgrading an existing hub.
                    if direction in _SWAP_PAN and not enabled(
                        self._entry, cam, "original_pan"
                    ):
                        direction = _SWAP_PAN[direction]
                    await stream.nudge(cam.peer.model, direction)
        except (MissError, PropertyError, SessionError, OSError):
            raise HomeAssistantError(
                "Control unavailable or unconfirmed. Check live video and camera position before retrying."
            ) from None
