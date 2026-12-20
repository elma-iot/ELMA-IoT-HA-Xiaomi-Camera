"""Experimental short alarm pulses on individually opted-in CW700S cameras."""

import asyncio
import logging

from homeassistant.components.siren import (
    ATTR_DURATION,
    SirenEntity,
    SirenEntityFeature,
)
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .entity import camera_device
from .experiments import enabled
from .wire.controls import MODEL, PropertyError
from .wire.session import SessionError

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)
_ERRORS = (PropertyError, SessionError, OSError)
_STOP_WARNING = (
    "Could not confirm that the camera siren stopped. "
    "Check the camera in Xiaomi Home immediately."
)


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    """Create a siren only after a read-only check of the actual 6.10 boolean."""

    async def discover(cam):
        try:
            async with asyncio.timeout(12):
                active = await cam.controls.client.siren_state()
        except _ERRORS:
            return
        if type(active) is bool and enabled(entry, cam, "siren"):
            cam.siren = AudibleAlarm(entry, cam, active)
            async_add_entities([cam.siren])

    for cam in getattr(entry.runtime_data, "cameras", ()):
        if (
            cam.peer.model == MODEL
            and cam.controls is not None
            and enabled(entry, cam, "siren")
        ):
            entry.async_create_background_task(
                hass, discover(cam), "ELMA initial siren status"
            )


class AudibleAlarm(SirenEntity):
    """A manual pulse, independent of detection alarms and the alert interval."""

    _attr_has_entity_name = True
    _attr_translation_key = "audible_alarm"
    _attr_supported_features = (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.DURATION
    )

    def __init__(self, entry, cam, active: bool):
        self._entry = entry
        self._cam = cam
        self._client = cam.controls.client
        self._attr_device_info = camera_device(cam)
        self._attr_unique_id = f"{cam.identity}_audible_alarm"
        self._attr_is_on = active
        self._closed = False
        self._job = None
        self._stop = asyncio.Event()

    @property
    def _busy(self):
        return self._job is not None and not self._job.done()

    def _publish(self, value):
        self._attr_is_on = value
        # Keep the manual OFF action reachable after a failed stop.
        self._attr_available = value is not None or self._client.siren_pending
        if self.hass is not None and not self._closed:
            self.async_write_ha_state()

    async def async_update(self):
        """Polling is read-only, including when the camera is already alarming."""
        if self._busy or self._closed:
            return
        try:
            async with asyncio.timeout(12):
                self._attr_is_on = await self._client.siren_state()
            self._attr_available = True
        except _ERRORS:
            self._attr_is_on = None
            self._attr_available = self._client.siren_pending

    async def async_toggle(self, **kwargs):
        raise ServiceValidationError("Use an explicit siren start or stop action.")

    async def async_turn_on(self, **kwargs):
        """Never queue starts. A second viewer cannot extend the first pulse."""
        duration = kwargs.get(ATTR_DURATION, 3)
        if (
            set(kwargs) - {ATTR_DURATION}
            or type(duration) is not int
            or not 1 <= duration <= 5
        ):
            raise ServiceValidationError("Choose a duration of 1 to 5 seconds.")
        if (
            self._closed
            or not enabled(self._entry, self._cam, "siren")
            or self._busy
            or self._client.siren_pending
            or self.is_on is not False
        ):
            raise HomeAssistantError("Camera siren is unavailable or already active.")
        self._stop.clear()
        started = asyncio.get_running_loop().create_future()
        # Own the worker through shutdown. Cancelling an HA service caller must
        # not cancel an in-flight write or prevent the matching stop.
        self._job = asyncio.create_task(self._pulse(duration, started))
        try:
            if not await asyncio.shield(started):
                raise HomeAssistantError(
                    _STOP_WARNING
                    if self._client.siren_pending
                    else "Could not confirm a camera siren start."
                )
        except asyncio.CancelledError:
            self._stop.set()
            await asyncio.shield(self._job)
            raise

    async def _pulse(self, duration, started):
        def confirmed():
            self._publish(True)
            started.set_result(True)

        final = None
        try:
            await self._client.pulse_siren(duration, self._stop, confirmed)
            final = False
        except PropertyError as exc:
            if exc.args == ("alarm_active",):
                final = True
        except Exception:  # noqa: BLE001 - never expose cloud responses
            final = None
        finally:
            if not started.done():
                started.set_result(False)
            self._finish(final)

    def _finish(self, final):
        if self._client.siren_pending:
            _LOGGER.error(_STOP_WARNING)
            final = None
        self._publish(final)

    async def _recover(self):
        try:
            await self._client.silence_siren()
        except Exception:  # noqa: BLE001 - never expose cloud responses
            self._finish(None)
        else:
            self._finish(False)

    async def async_turn_off(self, **kwargs):
        """Stop a pulse now or explicitly recover a previous unconfirmed stop."""
        if self._busy:
            self._stop.set()
        elif self._client.siren_pending:
            self._job = asyncio.create_task(self._recover())
        elif self.is_on:
            raise HomeAssistantError(
                "This alarm was started outside ELMA. Check Xiaomi Home."
            )
        else:
            return
        await asyncio.shield(self._job)
        if self._client.siren_pending:
            raise HomeAssistantError(_STOP_WARNING)

    async def async_shutdown(self):
        self._closed = True
        if self._busy:
            self._stop.set()
            await asyncio.shield(self._job)

    @callback
    def async_entity_id_changed(self, old_entity_id):
        """Keep the same device-bound timer and stop handle across a rename."""
        super().async_entity_id_changed(old_entity_id)

    async def async_will_remove_from_hass(self):
        await self.async_shutdown()
        await super().async_will_remove_from_hass()
