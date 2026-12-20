"""Serve the local Lovelace card without writing to a user's dashboard or www."""

import asyncio
import logging
from contextlib import suppress
from functools import partial
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.const import EVENT_COMPONENT_LOADED
from homeassistant.core import callback

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_PATH = Path(__file__).parent / "frontend"
_VERSION = "0.2.0a2"
_FILES = ("camera", "style", "gestures", "mic", "voice-processor")
_BASE = f"/{DOMAIN}/{_VERSION}/"
_MODULE = _BASE + "elma-camera.js"
_KEY = DOMAIN + "_overlay"


class _Overlay:
    def __init__(self, hass):
        self.hass = hass
        self.lock = asyncio.Lock()
        self.paths_ready = False
        self.registered = False
        self.frontend = None
        self.entries = set()
        self.unsubscribe = None

    async def component_loaded(self, event):
        if event.data.get("component") == "frontend":
            await self.ensure_loaded()

    async def ensure_loaded(self):
        async with self.lock:
            if not self.entries or self.registered:
                return
            if "frontend" not in self.hass.config.components:
                if self.unsubscribe is None:
                    self.unsubscribe = self.hass.bus.async_listen(
                        EVENT_COMPONENT_LOADED, self.component_loaded
                    )
                return
            # Core also supports installations without a frontend. Import only
            # after its setup completed so there is no optional dependency here.
            from homeassistant.components import frontend

            self.frontend = frontend
            if self.unsubscribe is not None:
                self.unsubscribe()
                self.unsubscribe = None
            try:
                if not self.paths_ready:
                    # Never expose a directory, integration code, configuration or media.
                    await self.hass.http.async_register_static_paths(
                        [
                            StaticPathConfig(
                                f"{_BASE}elma-{name}.js",
                                str(_PATH / f"elma-{name}.js"),
                                False,
                            )
                            for name in _FILES
                        ]
                    )
                    self.paths_ready = True
                if self.entries:
                    frontend.add_extra_js_url(self.hass, _MODULE)
                    self.registered = True
            except (OSError, RuntimeError, ValueError, KeyError):
                _LOGGER.warning(
                    "ELMA camera card registration failed. Existing camera entities remain available."
                )

    @callback
    def remove(self, entry_id):
        self.entries.discard(entry_id)
        if self.entries:
            return
        if self.unsubscribe is not None:
            self.unsubscribe()
            self.unsubscribe = None
        if self.registered:
            if self.frontend.DATA_EXTRA_MODULE_URL in self.hass.data:
                with suppress(KeyError):
                    self.frontend.remove_extra_js_url(self.hass, _MODULE)
            self.registered = False


async def async_register_overlay(hass, entry):
    """Register once on HA Core and wait for the frontend when it loads later."""
    overlay = hass.data.get(_KEY)
    if overlay is None:
        overlay = hass.data[_KEY] = _Overlay(hass)
    if entry.entry_id not in overlay.entries:
        overlay.entries.add(entry.entry_id)
        entry.async_on_unload(partial(overlay.remove, entry.entry_id))
    await overlay.ensure_loaded()
