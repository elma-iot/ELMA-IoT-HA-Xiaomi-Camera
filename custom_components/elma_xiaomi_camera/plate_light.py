"""One explicit, reversible CW700S spotlight change for a local color sample."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager

from .models import MODEL_700SA
from .plate_profiles import fixed_view

_LIGHT = "fill_light_enabled"
_READ = 15
_WRITE = 28
_HOLD = 4
_DENIED = (
    "Spotlight unavailable. Check the fixed camera view and current light setting."
)
_SETTINGS = "Set Night vision to Off, switch the spotlight off and set its brightness above zero."
_UNCERTAIN = "Could not confirm spotlight restoration. Check the camera in Xiaomi Home before reloading the integration."


class LightError(ValueError):
    """An authorized, verified exposure was not possible."""


class RestoreError(LightError):
    """Manual verification is required before any further light-assisted samples."""


async def _request(client, value=None):
    """Each write already includes a typed readback in CameraControls."""
    try:
        if value is None:
            async with asyncio.timeout(_READ):
                return await client.refresh()
        async with asyncio.timeout(_WRITE):
            return await client.set_property(_LIGHT, value)
    except Exception:  # noqa: BLE001 - suppress any vendor response or identifiers
        return None


def _verified(data, expected):
    return (
        isinstance(data, dict)
        and data.get("model") == MODEL_700SA
        and data.get(_LIGHT) is expected
    )


async def _restore(client, switched):
    if not switched:
        # An interrupted response may hide a delivered command. Refresh to
        # recover write permission, and avoid another write if already restored.
        current = await _request(client)
        if not _verified(current, True):
            return current
    result = await _request(client, False)
    if _verified(result, False):
        return result
    # The restore acknowledgement itself can be lost. Never replay a write.
    return await _request(client)


async def _settle(operation):
    """Drain even after repeated caller cancellation. A cloud write runs in a thread."""
    task = asyncio.create_task(operation, name="ELMA verified spotlight change")
    cancelled = False
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled = True
    return (None if task.cancelled() else task.result()), cancelled


@asynccontextmanager
async def temporary(cam, authorize, *, initial=False):
    """Expose one short capture window and restore through the original client."""
    controls = getattr(cam, "controls", None)
    client = getattr(controls, "client", None)
    if initial is not False or client is None:
        raise LightError(_DENIED)
    hub = getattr(cam, "hub", None)
    epoch = getattr(hub, "control_epoch", 0)
    owner = asyncio.current_task()

    def allowed():
        try:
            return (
                not controls.light_shutdown
                and cam.controls is controls
                and controls.client is client
                and controls.identity == cam.identity
                and cam.peer.model == MODEL_700SA
                and getattr(cam, "hub", None) is hub
                and not epoch % 2
                and getattr(hub, "control_epoch", 0) == epoch
                and fixed_view(cam)
                and authorize() is True
            )
        except Exception:  # noqa: BLE001 - any authorization error denies the attempt
            return False

    if not allowed() or controls.settings_lock.locked():
        raise LightError(_DENIED)
    if controls.light_uncertain:
        raise RestoreError(_UNCERTAIN)
    attempted = switched = False

    async def switch():
        nonlocal attempted
        if owner.cancelling() or not allowed():
            return None
        attempted = True
        return await _request(client, True)

    async with controls.settings_lock:
        controls.light_owner = owner
        controls.light_idle.clear()
        try:
            if not allowed() or controls.light_uncertain:
                raise LightError(_DENIED)
            current = await _request(client)
            if not current:
                raise LightError(_DENIED)
            controls.async_set_updated_data(current)
            if not allowed():
                raise LightError(_DENIED)
            brightness = current.get("fill_light_brightness")
            if not (
                _verified(current, False)
                and type(current.get("night_mode")) is int
                and current["night_mode"] == 0
                and type(brightness) is int
                and 0 < brightness <= 100
            ):
                raise LightError(_SETTINGS)
            try:
                result, cancelled = await _settle(switch())
                switched = _verified(result, True)
                if cancelled:
                    raise asyncio.CancelledError
                if not switched:
                    raise LightError(_DENIED)
                controls.async_set_updated_data(result)
                if not allowed():
                    raise LightError(_DENIED)
                try:
                    async with asyncio.timeout(_HOLD):
                        yield time.monotonic()
                except TimeoutError:
                    raise LightError("Spotlight capture timed out.") from None
                if not allowed():
                    raise LightError(_DENIED)
            finally:
                if attempted:
                    # This compensating write must run even after admin revocation.
                    final, cancelled = await _settle(_restore(client, switched))
                    if not _verified(final, False):
                        controls.light_uncertain = True
                        controls.data = {
                            k: v
                            for k, v in (controls.data_or_none or {}).items()
                            if k != _LIGHT
                        }
                        controls.async_update_listeners()
                        raise RestoreError(_UNCERTAIN) from None
                    controls.async_set_updated_data(final)
                    if cancelled:
                        raise asyncio.CancelledError
            if not allowed():
                raise LightError(_DENIED)
        finally:
            controls.light_owner = None
            controls.light_idle.set()


async def async_shutdown(cam):
    """End an outstanding capture before AccountService closes its session."""
    controls = getattr(cam, "controls", None)
    if controls is None or not hasattr(controls, "light_idle"):
        return
    controls.light_shutdown = True
    owner = controls.light_owner
    if owner is not None and owner is not asyncio.current_task():
        if not owner.cancelling():
            owner.cancel()
        try:
            async with asyncio.timeout(2 * _WRITE + 2 * _READ + _HOLD + 2):
                await controls.light_idle.wait()
        except TimeoutError:
            controls.light_uncertain = True
            raise RestoreError(_UNCERTAIN) from None
