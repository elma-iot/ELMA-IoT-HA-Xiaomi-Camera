"""Share one read-only LAN reachability check across the diagnostic entities."""

import logging
import math
import re
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from . import lan
from .const import DEFAULT_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class ElmaCoordinator(DataUpdateCoordinator[lan.Probe | None]):
    """A matching greeting indicates reachability only, never authentication."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        *,
        host: str | None = None,
        identity: str | None = None,
    ) -> None:
        """Tie polling to the selected device and config entry lifecycle."""
        if identity is None:
            identity = entry.unique_id
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{64}", identity):
            raise ConfigEntryError("Missing or invalid device identity")
        interval = entry.options.get("interval", DEFAULT_INTERVAL)
        if type(interval) is not int or not 60 <= interval <= 3600:
            raise ConfigEntryError("Invalid polling interval")
        self._identity = identity
        self._host = host if host is not None else entry.data["host"]
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=interval),
            always_update=False,
        )

    async def _async_update_data(self) -> lan.Probe | None:
        """Show offline on a failed greeting or address reuse, including at startup."""
        try:
            result = await lan.async_probe(self._host)
        except (lan.ProbeError, OSError):
            return None
        if (
            result.identity != self._identity
            or not math.isfinite(result.latency_ms)
            or result.latency_ms < 0
        ):
            return None
        return result


ElmaConfigEntry = ConfigEntry[ElmaCoordinator]
