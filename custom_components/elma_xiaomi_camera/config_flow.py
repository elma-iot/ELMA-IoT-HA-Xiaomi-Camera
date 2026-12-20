"""Pair the owner once, then bind explicitly selected cameras on the LAN."""

import threading
import time
from pathlib import Path

import probatio as vol
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import account, experiments
from .const import (
    DEFAULT_AUDIO,
    DEFAULT_FPS,
    DEFAULT_INTERVAL,
    DEFAULT_PLAYBACK,
    DEFAULT_QUALITY,
    DOMAIN,
    MAX_CAMERAS,
    TITLE,
    VERIFIED_PROFILES,
)
from .lan import ProbeError, async_probe, validate_host
from .storage import SessionStore, StorageError, account_id, consume_import
from .wire import cloud
from .wire.consumer import REGIONS
from .wire.session import SessionError

_METHODS = {"qr": "Scan a Xiaomi QR code", "import": "Use a prepared local sign-in"}
_SERVERS = {
    "sg": "Singapore",
    "de": "Europe (Germany)",
    "cn": "Mainland China",
    "i2": "India",
    "in": "India (legacy)",
    "ru": "Russia",
    "tw": "Taiwan",
    "us": "United States",
}


class ElmaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Support account entries alongside existing LAN-only diagnostics."""

    VERSION = 1

    def __init__(self):
        self._cancel = threading.Event()
        self._service = None
        self._current = None
        self._previous = []
        self._pending = None
        self._region = "sg"
        self._candidates = {}
        self._timeout = None

    @callback
    def async_remove(self):
        self._cancel.set()
        if self._timeout:
            self._timeout.cancel()
        if self._pending and not self._pending.done():
            self._pending.cancel()
        if self._service:
            self._service.close()
            self._service = None
        self._candidates.clear()

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            if (
                user_input.get("method") == "lan"
                or user_input.get(CONF_HOST)
                or user_input.get(CONF_NAME)
            ):
                return await self._legacy("user", user_input)
            self._region = user_input.get("region")
            if self._region not in REGIONS:
                return self.async_abort(reason="invalid_region")
            return await self._login(user_input.get("method"))
        return self._form("user")

    def _form(self, step, defaults=None, errors=None):
        fields = {}
        if step == "user":
            fields[vol.Required("method", default="qr")] = vol.In(
                {**_METHODS, "lan": "LAN diagnostics only"}
            )
            fields[
                data_entry_flow.Required(
                    "region",
                    default="sg",
                    visible={"field": "method", "operator": "not_eq", "value": "lan"},
                )
            ] = vol.In(_SERVERS)
            legacy = {"field": "method", "operator": "not_in", "value": list(_METHODS)}
            fields[data_entry_flow.Optional(CONF_HOST, visible=legacy)] = str
            fields[data_entry_flow.Optional(CONF_NAME, visible=legacy)] = str
        else:
            fields[vol.Required(CONF_HOST)] = str
            fields[vol.Required(CONF_NAME)] = str
        return self.async_show_form(
            step_id=step,
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(fields), defaults or {}
            ),
            errors=errors or {},
        )

    async def _legacy(self, step, user_input):
        current = self._current
        if user_input is None:
            return self._form(step, current.data)
        errors = {}
        name = user_input.get(CONF_NAME, "").strip()
        if not name or len(name) > 60 or not name.isprintable():
            errors[CONF_NAME] = "invalid_name"
        try:
            host = validate_host(user_input.get(CONF_HOST, "").strip())
        except ProbeError:
            errors[CONF_HOST] = "invalid_host"
        if errors:
            return self._form(step, user_input, errors)
        try:
            result = await async_probe(host)
        except ProbeError:
            return self._form(step, user_input, {"base": "cannot_connect"})
        data = {CONF_HOST: host, CONF_NAME: name}
        await self.async_set_unique_id(result.identity)
        if current:
            self._abort_if_unique_id_mismatch()
            return self.async_update_reload_and_abort(current, data=data, title=name)
        self._abort_if_unique_id_configured()
        if self._duplicate([result.identity]):
            return self.async_abort(reason="already_configured")
        return self.async_create_entry(title=name, data=data)

    async def async_step_reconfigure(self, user_input=None):
        self._current = self._get_reconfigure_entry()
        data = self._current.data
        if "account" not in data:
            return await self._legacy("reconfigure", user_input)
        self._region = data["region"]
        try:
            self._service, self._previous = await SessionStore(
                self.hass, data["account"]
            ).load(self._region)
        except (StorageError, OSError):
            return await self.async_step_reauth_confirm()
        return await self.async_step_discover()

    async def async_step_reauth(self, entry_data):
        self._current = self._get_reauth_entry()
        self._region = self._current.data["region"]
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        if user_input is not None:
            return await self._login(user_input.get("method"))
        return self.async_show_form(
            step_id="reauth_confirm",
            description_placeholders={"region": _SERVERS[self._region]},
            data_schema=vol.Schema(
                {vol.Required("method", default="qr"): vol.In(_METHODS)}
            ),
        )

    async def _login(self, method):
        if method == "import":
            path = Path(self.hass.config.path(".storage", f"{DOMAIN}.import"))
            try:
                self._service = await self.hass.async_add_executor_job(
                    consume_import, path, self._region
                )
            except StorageError:
                return self.async_abort(reason="import_failed")
            return await self.async_step_discover()
        if method != "qr":
            return self.async_abort(reason="login_failed")
        try:
            challenge = await self.hass.async_add_executor_job(cloud.new_challenge)
        except (SessionError, OSError):
            return self.async_abort(reason="login_failed")
        qr = selector.QrCodeSelector(
            selector.QrCodeSelectorConfig(
                data=challenge.location,
                scale=5,
                error_correction_level=selector.QrErrorCorrectionLevel.MEDIUM,
            )
        )
        self._pending = self.hass.async_create_background_task(
            self._approve(challenge), f"{DOMAIN} QR approval"
        )
        self._timeout = self.hass.loop.call_later(600, self.async_remove)
        return self.async_show_form(
            step_id="scan", data_schema=vol.Schema({vol.Optional("qr_code"): qr})
        )

    async def _approve(self, challenge):
        try:
            service = await self.hass.async_add_executor_job(
                cloud.wait_for_approval, challenge, self._region, self._cancel
            )
        except (SessionError, OSError):
            return
        if self._cancel.is_set():
            service.close()
        else:
            self._service = service

    async def async_step_scan(self, user_input=None):
        if self._pending.done():
            return await self.async_step_discover()
        return await self.async_step_wait()

    async def async_step_wait(self, user_input=None):
        if self._pending.done():
            return self.async_show_progress_done(next_step_id="discover")
        return self.async_show_progress(
            step_id="wait", progress_action="approval", progress_task=self._pending
        )

    async def async_step_discover(self, user_input=None):
        service = self._service
        if not service or self._cancel.is_set():
            return self.async_abort(reason="login_failed")
        await self.async_set_unique_id(account_id(service))
        if self._current:
            self._abort_if_unique_id_mismatch()
        else:
            self._abort_if_unique_id_configured()
        if self._timeout:
            self._timeout.cancel()
        self._timeout = self.hass.loop.call_later(600, self.async_remove)
        try:
            self._candidates = await account.discover(service)
        except (SessionError, OSError) as exc:
            if (
                account.auth_expired(exc)
                and self.source == config_entries.SOURCE_RECONFIGURE
            ):
                self._timeout.cancel()
                service.close()
                self._service = None
                return await self.async_step_reauth_confirm()
            return self.async_abort(reason="inventory_failed")
        if not self._candidates:
            return self.async_abort(reason="no_cameras")
        return await self.async_step_cameras()

    def _duplicate(self, identities):
        return any(
            entry is not self._current
            and (
                entry.unique_id in identities
                or set(identities).intersection(entry.data.get("cameras", []))
            )
            for entry in self._async_current_entries()
        )

    async def async_step_cameras(self, user_input=None):
        service = self._service
        if not service or self._cancel.is_set() or time.monotonic() >= service.deadline:
            return self.async_abort(reason="login_failed")
        errors = {}
        if user_input is not None:
            manual = user_input.get("manual_ips", "").strip()
            field = "manual_ips" if manual else "cameras"
            try:
                hosts = user_input.get("cameras", [])
                if type(hosts) is not list:
                    raise ProbeError
                if manual:
                    hosts = [
                        *hosts,
                        *(item.strip() for item in manual.split(",", MAX_CAMERAS)),
                    ]
                records = await account.bind(self.hass, self._candidates, hosts)
            except ProbeError:
                errors[field] = "invalid_selection"
            except (SessionError, OSError):
                errors[field] = "binding_failed"
            else:
                return await self._finish(
                    records, auto_add=user_input.get("auto_add", False)
                )
        schema = vol.Schema(
            {
                vol.Optional("cameras"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=account.choices(self._candidates),
                        multiple=True,
                        custom_value=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Optional("manual_ips"): str,
                **(
                    {vol.Optional("auto_add", default=False): bool}
                    if not self._current
                    else {}
                ),
            }
        )
        if self._previous:
            schema = self.add_suggested_values_to_schema(
                schema, {"cameras": [row["host"] for row in self._previous]}
            )
        return self.async_show_form(
            step_id="cameras", data_schema=schema, errors=errors
        )

    async def _finish(self, records, auto_add=False):
        if self._cancel.is_set():
            return self.async_abort(reason="login_failed")
        ids = [account.identity(row["did"]) for row in records]
        if self.source == config_entries.SOURCE_REAUTH:
            previous = list(self._current.data["cameras"])
            if set(ids) != set(previous):
                return self.async_abort(reason="unique_id_mismatch")
            records = [records[ids.index(key)] for key in previous]
            ids = previous
        if self._duplicate(ids):
            return self.async_abort(reason="already_configured")
        data = {"account": self.unique_id, "region": self._region, "cameras": ids}
        # Remember explicitly omitted devices. A future reload should append
        # new cameras without overriding a user's deliberate selection.
        excluded = (
            set(self._current.data.get("excluded", ())) if self._current else set()
        )
        if self.source != config_entries.SOURCE_REAUTH:
            excluded.update(account.identity(did) for did in self._candidates)
            if self._current:
                excluded.update(self._current.data.get("cameras", ()))
        excluded.difference_update(ids)
        if excluded:
            data["excluded"] = sorted(excluded)
        try:
            await SessionStore(self.hass, self.unique_id).save(self._service, records)
        except (StorageError, OSError):
            return self.async_abort(reason="storage_failed")
        if self._current:
            return self.async_update_reload_and_abort(self._current, data=data)
        return self.async_create_entry(
            title=TITLE, data=data, options={"auto_add": auto_add}
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ElmaOptions()


class ElmaOptions(config_entries.OptionsFlowWithReload):
    """Reload just this integration after local playback preferences change."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        entry = self.config_entry

        def option(name, default):
            return vol.Required(name, default=entry.options.get(name, default))

        fields = {
            option("interval", DEFAULT_INTERVAL): vol.All(
                vol.Coerce(int), vol.Range(min=60, max=3600)
            )
        }
        if "account" in getattr(entry, "data", {}):
            for feature, models in experiments.FEATURES.items():
                choices = [
                    {"label": f"{cam.name} ({cam.peer.model})", "value": cam.identity}
                    for cam in getattr(
                        getattr(entry, "runtime_data", None), "cameras", ()
                    )
                    if cam.peer.model in models
                ]
                if choices:
                    key = "experimental_" + feature
                    active = entry.options.get(key, ())
                    previous = [
                        v["value"]
                        for v in choices
                        if isinstance(active, (list, tuple)) and v["value"] in active
                    ]
                    fields[vol.Optional(key, default=previous)] = (
                        selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=choices,
                                multiple=True,
                                custom_value=False,
                                mode=selector.SelectSelectorMode.DROPDOWN,
                            )
                        )
                    )
            fields.update(
                {
                    option("playback", DEFAULT_PLAYBACK): vol.In(
                        {
                            "mjpeg": "MJPEG (silent)",
                            "hevc": "HEVC (HLS)",
                            "h264": "H.264 (HLS)",
                        }
                    ),
                    option("fps", DEFAULT_FPS): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=15)
                    ),
                    option("auto_add", False): bool,
                    data_entry_flow.Required(
                        "audio",
                        default=entry.options.get("audio", DEFAULT_AUDIO),
                        visible={
                            "field": "playback",
                            "operator": "in",
                            "value": ["h264", "hevc"],
                        },
                    ): bool,
                }
            )
            if len(VERIFIED_PROFILES) > 1:
                fields[option("quality", DEFAULT_QUALITY)] = vol.All(
                    vol.Coerce(int), vol.In(list(VERIFIED_PROFILES))
                )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))
