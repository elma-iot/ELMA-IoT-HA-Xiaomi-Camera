"""Allowlisted, in-memory metrics only. Never probe or include raw error text."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


def _probe(coordinator):
    if coordinator is None or not coordinator.last_update_success:
        return {"reachable": None, "latency_ms": None}
    sample = coordinator.data
    return {
        "reachable": sample is not None,
        "latency_ms": sample.latency_ms if sample is not None else None,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict:
    """No addresses, account or device IDs, tokens, images, messages or URLs."""
    runtime = getattr(entry, "runtime_data", None)
    if "account" not in entry.data:
        return _probe(runtime)
    if runtime is None:
        return {"loaded": False}
    return {
        "loaded": True,
        "reauthentication_required": runtime.service.expired,
        "cameras": [
            {
                **_probe(cam.coordinator),
                "streaming": cam.hub.streaming,
                "video_packets": cam.hub.frames,
                "audio_packets": cam.hub.audio_packets,
                "retries": cam.hub.retries,
                "controls_available": bool(
                    cam.controls
                    and cam.controls.last_update_success
                    and cam.controls.data
                ),
            }
            for cam in runtime.cameras
        ],
    }
