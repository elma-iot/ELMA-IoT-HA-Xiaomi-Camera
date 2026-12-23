"""Pair the owner once, then bind explicitly selected cameras on the LAN."""

import re
import threading
import time
from copy import deepcopy
from pathlib import Path

import probatio as vol
from homeassistant import config_entries, data_entry_flow
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from . import account, auto_update, experiments, updates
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
from .models import MODEL_700SA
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
_PLATES = "plate_monitoring"
_SHA256 = re.compile(r"[0-9a-f]{64}")
_VEHICLES = frozenset(f"vehicle_{number}" for number in range(1, 17))
_SIDES = {
    "off": "Off",
    "front": "Front reference view",
    "rear": "Rear reference view",
    "either": "Front or rear reference view",
}
_MONITORING = {"off": "Off", "either": "On · fixed view"}


async def _profile_info(hass, cam):
    """Review the profile format, digest and numbered aliases without descriptors."""
    from .plate_profiles import async_profile_info

    try:
        digest, aliases, *mode = await async_profile_info(hass, cam)
    except (OSError, ValueError):
        return None
    if (
        (mode and (len(mode) != 1 or type(mode[0]) is not bool))
        or type(digest) is not str
        or not _SHA256.fullmatch(digest)
        or type(aliases) is not list
        or not 1 <= len(aliases) <= len(_VEHICLES)
        or not all(type(alias) is str and alias in _VEHICLES for alias in aliases)
        or len(set(aliases)) != len(aliases)
    ):
        return None
    if mode and mode[0]:
        return digest, tuple(aliases), True
    return digest, tuple(aliases)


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
            if _PLATES in self._current.options:
                # A camera omitted during reconfiguration must not resume a
                # background reader if it is ever enrolled again.
                options = dict(self._current.options)
                selected = options.pop(_PLATES)
                if isinstance(selected, dict):
                    retained = {k: v for k, v in selected.items() if k in ids}
                    if retained:
                        options[_PLATES] = retained
                return self.async_update_reload_and_abort(
                    self._current, data=data, options=options
                )
            return self.async_update_reload_and_abort(self._current, data=data)
        return self.async_create_entry(
            title=TITLE, data=data, options={"auto_add": auto_add}
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ElmaOptions()


class ElmaOptions(config_entries.OptionsFlowWithReload):
    """Only saving camera settings should reload this integration."""

    _review = None
    _checking = False
    _previous = None
    _automatic = None
    _vehicle_admin = None
    _vehicle_target = None
    _vehicle_pending = False

    @callback
    def async_remove(self):
        """Closing the options flow revokes approval for further camera changes."""
        self._vehicle_admin = self._vehicle_target = None
        self._vehicle_pending = False

    async def async_step_init(self, user_input=None):
        # The menu schema also accepts an empty submission. Never save it as options.
        if not user_input and (user_id := updates.admin_id()):
            menu = [
                "preferences",
                "check_updates",
                "previous_versions",
                "automatic_updates",
            ]
            if self._vehicle_cameras():
                self._vehicle_admin = user_id
                menu.insert(1, "vehicle_arrivals")
            return self.async_show_menu(
                step_id="init",
                menu_options=menu,
            )
        return await self.async_step_preferences(user_input or None)

    def _vehicle_cameras(self):
        """Only a current CW700S binding can receive an explicit opt-in."""
        entry = self.config_entry
        if "account" not in getattr(entry, "data", {}):
            return {}
        return {
            cam.identity: cam
            for cam in getattr(getattr(entry, "runtime_data", None), "cameras", ())
            if cam.peer.model == MODEL_700SA
            and type(cam.identity) is str
            and _SHA256.fullmatch(cam.identity)
        }

    async def async_step_vehicle_arrivals(self, user_input=None):
        """Read only the profile for the explicitly selected camera."""
        if not self._vehicle_admin or updates.admin_id() != self._vehicle_admin:
            return self.async_abort(reason="update_admin_required")
        cameras = self._vehicle_cameras()
        if not cameras:
            return self.async_abort(reason="vehicle_changed")
        if user_input is None or self._vehicle_pending:
            choices = [
                {"label": cam.name, "value": key} for key, cam in cameras.items()
            ]
            return self.async_show_form(
                step_id="vehicle_arrivals",
                data_schema=vol.Schema(
                    {
                        vol.Required("camera"): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=choices,
                                mode=selector.SelectSelectorMode.DROPDOWN,
                                custom_value=False,
                            )
                        )
                    }
                ),
            )
        key = user_input.get("camera")
        if type(key) is not str or key not in cameras:
            return self.async_abort(reason="vehicle_changed")
        cam = cameras[key]
        entry = self.config_entry
        options = deepcopy(dict(entry.options))
        self._vehicle_pending = True
        try:
            info = await _profile_info(self.hass, cam)
        finally:
            self._vehicle_pending = False
        self._vehicle_target = (key, cam, info, entry, options)
        return await self.async_step_vehicle_arrival_mode()

    def _vehicle_current(self, target):
        key, cam, _, entry, options = target
        return (
            self._vehicle_target is target
            and self.hass.config_entries.async_get_entry(self.handler) is entry
            and entry.options == options
            and self._vehicle_cameras().get(key) is cam
        )

    async def _prepare_vehicle(self, target, submitted, side, vehicles):
        """Revalidate consent before each camera change and before activation."""
        from . import plate_profiles, plate_store

        key, cam, info, entry, _ = target
        admin = self._vehicle_admin
        controls = getattr(cam, "controls", None)
        approval = self._vehicle_pending = object()

        def authorize():
            return (
                self._vehicle_pending is approval
                and self._vehicle_admin == admin == updates.admin_id()
                and self._vehicle_current(target)
                and entry.state is config_entries.ConfigEntryState.LOADED
                and entry.disabled_by is None
                and getattr(cam, "controls", None) is controls
                and submitted.get("confirm") is True
                and submitted.get("side") == side
                and submitted.get("vehicles") == vehicles
            )

        try:
            async with plate_store.edit_guard(self.hass, key):
                current = await _profile_info(self.hass, cam)
                if not authorize():
                    return "vehicle_changed"
                if current is None:
                    return "vehicle_profile"
                if current != info:
                    return "vehicle_changed"
                # A previously fixed view may have changed in Xiaomi Home.
                prepared = await plate_profiles.async_prepare(cam, authorize)
                if not authorize():
                    return "vehicle_changed"
                if prepared is not True:
                    return "vehicle_fixed_view"
                if await _profile_info(self.hass, cam) != info:
                    return "vehicle_changed"
            if not authorize():
                return "vehicle_changed"
            if not plate_profiles.fixed_view(cam):
                return "vehicle_fixed_view"
        except ValueError:
            return "vehicle_busy"
        finally:
            self._vehicle_pending = False
        return None

    def _save_vehicle(self, key, selection):
        """Update just this identity and never save a disabled placeholder."""
        self._vehicle_target = None
        data = dict(self.config_entry.options)
        selected = dict(data.get(_PLATES, {}))
        if selection is None:
            selected.pop(key, None)
        else:
            selected[key] = selection
        if selected:
            data[_PLATES] = selected
        else:
            data.pop(_PLATES, None)
        return self.async_create_entry(data=data)

    async def async_step_vehicle_arrival_mode(self, user_input=None):
        """Confirm background operation and pin the calibrated private profile."""
        if not self._vehicle_admin or updates.admin_id() != self._vehicle_admin:
            return self.async_abort(reason="update_admin_required")
        if not self._vehicle_target or self._vehicle_pending:
            return self.async_abort(reason="vehicle_changed")
        target = self._vehicle_target
        key, cam, info, _, options = target
        if not self._vehicle_current(target):
            return self.async_abort(reason="vehicle_changed")
        settings = options.get(_PLATES, {})
        if not isinstance(settings, dict):
            return self.async_abort(reason="vehicle_changed")
        saved = settings.get(key, {})
        if not isinstance(saved, dict):
            saved = {}
        side = saved.get("side")
        aliases = info[1] if info else ()
        # Preserve filters on paired profiles. A new slot has only one view.
        paired = len(info) == 2 if info else side in ("front", "rear")
        modes = _SIDES if paired else _MONITORING
        previous = saved.get("vehicles", aliases)
        vehicles = [
            v for v in aliases if isinstance(previous, (list, tuple)) and v in previous
        ]
        errors = {} if info else {"base": "vehicle_profile"}
        if user_input is not None:
            side = user_input.get("side")
            if type(side) is not str or side not in modes:
                return self.async_abort(reason="vehicle_changed")
            if side == "off":
                return self._save_vehicle(key, None)
            if user_input.get("confirm") is not True:
                errors["confirm"] = "vehicle_confirm"
            if info:
                chosen = user_input.get("vehicles")
                if (
                    type(chosen) is not list
                    or not 1 <= len(chosen) <= len(aliases)
                    or not all(type(v) is str and v in aliases for v in chosen)
                    or len(set(chosen)) != len(chosen)
                ):
                    errors["vehicles"] = "vehicle_selection"
                    vehicles = []
                else:
                    vehicles = list(chosen)
            if not errors:
                error = await self._prepare_vehicle(target, user_input, side, vehicles)
                if updates.admin_id() != self._vehicle_admin:
                    return self.async_abort(reason="update_admin_required")
                if error == "vehicle_changed" or not self._vehicle_current(target):
                    return self.async_abort(reason="vehicle_changed")
                if error:
                    errors["base"] = error
                else:
                    return self._save_vehicle(
                        key,
                        {"side": side, "profile": info[0], "vehicles": vehicles},
                    )
        fields = {
            vol.Required(
                "side", default=side if type(side) is str and side in modes else "off"
            ): vol.In(modes)
        }
        if aliases:
            fields[vol.Optional("vehicles", default=vehicles)] = (
                selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(aliases),
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                        custom_value=False,
                    )
                )
            )
        fields[vol.Required("confirm", default=False)] = bool
        return self.async_show_form(
            step_id="vehicle_arrival_mode",
            description_placeholders={
                "camera": cam.name,
                "profile": "/elma-vehicle-arrivals",
            },
            data_schema=vol.Schema(fields),
            errors=errors,
        )

    async def async_step_check_updates(self, user_input=None):
        """Run the public metadata lookup only on explicit administrator selection."""
        user_id = updates.admin_id()
        if not user_id:
            return self.async_abort(reason="update_admin_required")
        # A second submission must not replace the version under review.
        if self._checking:
            return await self.async_step_init()
        self._checking = True
        try:
            info = await updates.check(self.hass)
        finally:
            self._checking = False
        if updates.admin_id() != user_id:
            return self.async_abort(reason="update_admin_required")
        if (
            info.status == "available"
            and info.can_install is True
            and info.installed
            and info.latest
            and info.entity_id
        ):
            self._review = (user_id, info)
            return await self.async_step_confirm_install()
        status = info.status
        if status not in (
            "current",
            "unmanaged",
            "unavailable",
            "blocked",
            "busy",
            "pending_restart",
            "prerelease",
            "refresh_failed",
            "pending_hacs",
        ):
            status = "unavailable"
        return self.async_abort(
            reason=f"update_{status}", description_placeholders=self._versions(info)
        )

    @staticmethod
    def _versions(info):
        return {
            "installed": info.installed or "—",
            "latest": info.latest or "—",
            "releases": updates.RELEASES_URL,
        }

    async def async_step_previous_versions(self, user_input=None):
        """Review a bounded list once and keep the original HACS targets in memory."""
        user_id = updates.admin_id()
        if not user_id or self._previous and self._previous[0] != user_id:
            return self.async_abort(reason="update_admin_required")
        if auto_update.enabled(self.hass):
            return self.async_abort(reason="downgrade_automatic")
        if self._previous is None:
            if self._checking or user_input is not None:
                return await self.async_step_init()
            self._checking = True
            try:
                choices = await updates.previous(self.hass)
            finally:
                self._checking = False
            if updates.admin_id() != user_id:
                return self.async_abort(reason="update_admin_required")
            if auto_update.enabled(self.hass):
                return self.async_abort(reason="downgrade_automatic")
            versions = {
                info.latest: info
                for info in choices
                if info.status == "downgrade"
                and info.can_install is True
                and info.installed
                and info.latest
                and info.entity_id
            }
            if not versions:
                return self.async_abort(
                    reason="downgrade_unavailable",
                    description_placeholders={"releases": updates.RELEASES_URL},
                )
            self._previous = (user_id, versions)
        _, versions = self._previous
        if user_input is None:
            return self.async_show_form(
                step_id="previous_versions",
                description_placeholders={
                    "installed": next(iter(versions.values())).installed,
                    "releases": updates.RELEASES_URL,
                },
                data_schema=vol.Schema(
                    {
                        vol.Required("version"): selector.SelectSelector(
                            selector.SelectSelectorConfig(
                                options=list(versions),
                                mode=selector.SelectSelectorMode.DROPDOWN,
                                custom_value=False,
                            )
                        )
                    }
                ),
            )
        self._previous = None
        version = user_input.get("version")
        if type(version) is not str or version not in versions:
            return self.async_abort(reason="update_cancelled")
        self._review = (user_id, versions[version])
        return await self.async_step_confirm_downgrade()

    async def async_step_confirm_install(self, user_input=None):
        return await self._confirm(user_input, "confirm_install", "available")

    async def async_step_confirm_downgrade(self, user_input=None):
        return await self._confirm(user_input, "confirm_downgrade", "downgrade")

    async def _confirm(self, user_input, step, expected):
        """Consume a version review once, with the same authenticated administrator."""
        if not self._review or self._review[0] != updates.admin_id():
            self._review = None
            return self.async_abort(reason="update_admin_required")
        _, info = self._review
        if info.status != expected:
            self._review = None
            return self.async_abort(reason="update_cancelled")
        if expected == "downgrade" and auto_update.enabled(self.hass):
            self._review = None
            return self.async_abort(reason="downgrade_automatic")
        if user_input is None:
            return self.async_show_form(
                step_id=step,
                description_placeholders=self._versions(info),
                data_schema=vol.Schema({vol.Required("confirm", default=False): bool}),
            )
        self._review = None
        if user_input.get("confirm") is not True:
            return self.async_abort(reason="update_cancelled")
        installed = await updates.install(self.hass, info)
        # An abort result ends the options flow without saving settings or reloading.
        return self.async_abort(
            reason="update_requested" if installed else "update_failed",
            description_placeholders=self._versions(info),
        )

    async def async_step_automatic_updates(self, user_input=None):
        """A system-wide, explicit opt-in managed outside of camera preferences."""
        user_id = updates.admin_id()
        if not user_id or self._automatic and self._automatic[0] != user_id:
            return self.async_abort(reason="update_admin_required")
        current = auto_update.enabled(self.hass)
        prereleases = auto_update.includes_prereleases(self.hass)
        if user_input is None:
            self._automatic = (user_id, current, prereleases)
            return self.async_show_form(
                step_id="automatic_updates",
                data_schema=vol.Schema(
                    {
                        vol.Required("enabled", default=current): bool,
                        vol.Required("include_prereleases", default=prereleases): bool,
                    }
                ),
            )
        selected = user_input.get("enabled")
        include = user_input.get("include_prereleases")
        review, self._automatic = self._automatic, None
        if (
            review != (user_id, current, prereleases)
            or type(selected) is not bool
            or type(include) is not bool
        ):
            return self.async_abort(reason="automatic_changed")
        if include and not selected and not current:
            return self.async_abort(reason="automatic_requires_enabled")
        # Turning off the main switch also revokes any prerelease permission.
        include = selected and include
        if (selected, include) == (current, prereleases):
            return self.async_abort(reason="automatic_unchanged")
        if not await auto_update.configure(
            self.hass, user_id, selected, include_prereleases=include
        ):
            return self.async_abort(reason="automatic_failed")
        if include:
            return self.async_abort(reason="automatic_prereleases")
        return self.async_abort(
            reason="automatic_enabled" if selected else "automatic_disabled"
        )

    async def async_step_preferences(self, user_input=None):
        if user_input is not None:
            # This form neither grants nor revokes background video permission.
            entry = self.hass.config_entries.async_get_entry(self.handler)
            data = dict(getattr(entry, "options", {}))
            data.update({k: v for k, v in user_input.items() if k != _PLATES})
            return self.async_create_entry(data=data)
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
        return self.async_show_form(
            step_id="preferences", data_schema=vol.Schema(fields)
        )
