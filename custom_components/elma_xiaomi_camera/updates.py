"""User-requested release metadata and version-pinned Home Assistant updates."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass

import aiohttp
from homeassistant import loader
from homeassistant.components import update
from homeassistant.components.http import (
    KEY_AUTHENTICATED,
    KEY_HASS_USER,
    current_request,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.const import __version__ as CORE_VERSION
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import async_get_platforms
from packaging.version import Version

from .const import DOMAIN

_REPO = "elma-iot/ELMA-IoT-HA-Xiaomi-Camera"
# Both Marketplace and HACS 2 use the GitHub repository ID for entity and device.
_REPO_ID = "1503705249"
_PROVIDERS = ("marketplace", "hacs")
RELEASES_URL = f"https://github.com/{_REPO}/releases"
_API = f"https://api.github.com/repos/{_REPO}/releases"
_LIMIT = 512 * 1024
_PAGE = 20
_INSTALLING = f"{DOMAIN}.installing"
_REQUIRED = (
    update.UpdateEntityFeature.INSTALL | update.UpdateEntityFeature.SPECIFIC_VERSION
)
_VERSION = re.compile(
    r"v?(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}(?:(?:a|b|rc)[1-9][0-9]{0,5})?"
)


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    """Only validated versions and the bound HA entity are shared with the flow."""

    installed: str | None
    latest: str | None
    entity_id: str | None
    status: str
    can_install: bool = False


def admin_id() -> str | None:
    """Require the authenticated HTTP administrator for this request."""
    request = current_request.get()
    if request is None or request.get(KEY_AUTHENTICATED) is not True:
        return None
    user = request.get(KEY_HASS_USER)
    if (
        getattr(user, "is_active", None) is True
        and getattr(user, "is_admin", None) is True
        and type(getattr(user, "id", None)) is str
        and user.id
    ):
        return user.id
    return None


def _version(raw):
    return raw if type(raw) is str and _VERSION.fullmatch(raw) else None


def _installed(hass):
    return _version(
        loader.async_get_loaded_integration(hass, DOMAIN).manifest.get("version")
    )


def _parse_releases(raw: bytes) -> list[str]:
    releases = json.loads(raw.decode("utf-8"))
    if type(releases) is not list or len(releases) > _PAGE:
        raise ValueError
    tags = []
    for item in releases:
        if type(item) is not dict or type(item.get("draft")) is not bool:
            raise ValueError
        if item["draft"]:
            continue
        tag = _version(item.get("tag_name"))
        if not tag or not tag.startswith("v"):
            continue
        if (
            type(item.get("id")) is not int
            or item["id"] < 1
            or item.get("url") != f"{_API}/{item['id']}"
            or item.get("html_url") != f"{RELEASES_URL}/tag/{tag}"
            or item.get("prerelease") is not Version(tag).is_prerelease
            or tag in tags
        ):
            raise ValueError
        tags.append(tag)
    return sorted(tags, key=Version, reverse=True)


async def _public_tags():
    """One anonymous page, no cookies, ambient proxy credentials or redirects."""
    headers = {
        "Accept": "application/vnd.github+json",
        "Accept-Encoding": "identity",
        "User-Agent": "ELMA-IoT-Xiaomi-Camera",
    }
    async with (
        asyncio.timeout(9),
        aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(),
            trust_env=False,
            auto_decompress=False,
            timeout=aiohttp.ClientTimeout(total=8, connect=4),
        ) as session,
        session.get(
            f"{_API}?per_page={_PAGE}", headers=headers, allow_redirects=False
        ) as response,
    ):
        if (
            response.status != 200
            or response.content_type != "application/json"
            or (response.content_length or 0) > _LIMIT
        ):
            raise ValueError
        body = bytearray()
        async for chunk in response.content.iter_chunked(16384):
            if len(body) + len(chunk) > _LIMIT:
                raise ValueError
            body.extend(chunk)
        return _parse_releases(bytes(body))


def _bound_entity(hass):
    """Require one provider, its live platform and both matching registry rows."""
    registry = er.async_get(hass)
    providers = [
        (name, eid)
        for name in _PROVIDERS
        if (eid := registry.async_get_entity_id("update", name, _REPO_ID))
    ]
    if not providers:
        return None
    if len(providers) != 1:
        # Never guess which installation to write during provider migration.
        raise ValueError
    provider, eid = providers[0]
    row = registry.async_get(eid)
    if (
        not row
        or row.disabled
        or row.entity_id != eid
        or row.platform != provider
        or row.domain != "update"
        or row.unique_id != _REPO_ID
        or not row.device_id
        or not row.config_entry_id
    ):
        raise ValueError
    entry = hass.config_entries.async_get_entry(row.config_entry_id)
    device = dr.async_get(hass).async_get(row.device_id)
    if (
        not entry
        or entry.entry_id != row.config_entry_id
        or entry.domain != provider
        or entry.state != ConfigEntryState.LOADED
        or not device
        or device.disabled
        or device.config_entry_id != entry.entry_id
        or (provider, _REPO_ID) not in device.identifiers
    ):
        raise ValueError
    matches = [
        p.entities[eid]
        for p in async_get_platforms(hass, provider)
        if p.domain == "update"
        and p.platform_name == provider
        and p.config_entry is entry
        and eid in p.entities
        and p.entities[eid].platform is p
    ]
    if len(matches) != 1:
        raise ValueError
    entity = matches[0]
    data = entity.repository.data
    if (
        entity.unique_id != _REPO_ID
        or entity.entity_id != eid
        or not entity.available
        or str(data.id) != _REPO_ID
        or not data.full_name.isascii()
        or data.full_name.casefold() != _REPO.casefold()
        or data.category != "integration"
        or data.domain != DOMAIN
        or data.installed is not True
    ):
        raise ValueError
    return entity


def _supports_install(hass, entity, state):
    return (
        state.attributes.get("supported_features") == entity.supported_features
        and (entity.supported_features & _REQUIRED) == _REQUIRED
        and hass.services.has_service("update", "install")
    )


def _marketplace(entity):
    return entity.platform.platform_name == "marketplace"


def _busy(hass, entity, attrs):
    """Marketplace can hold its install lock before publishing any progress."""
    return (
        hass.data.get(_INSTALLING)
        or entity.in_progress is not False
        or attrs.get("in_progress") is not False
        or (_marketplace(entity) and entity.repository.installing is not False)
    )


def _tagged(entity):
    """The displayed version must come from a release, never a branch or hash."""
    data = entity.repository.data
    branch = getattr(data, "default_branch", None)
    return (
        bool(_version(entity.installed_version))
        and data.releases is True
        and (not branch or branch != getattr(data, "selected_tag", None))
        and (
            not _marketplace(entity)
            or data.installed_version == entity.installed_version
        )
    )


def managed(
    hass: HomeAssistant,
    *,
    require_prereleases: bool = False,
    user_id: str | None = None,
) -> bool:
    """Whether the exact repository is managed and idle, even if up to date."""
    try:
        entity = _bound_entity(hass)
        if entity is None:
            return False
        state = hass.states.get(entity.entity_id)
        return (
            state is not None
            and state.state in (STATE_ON, STATE_OFF)
            and not _busy(hass, entity, state.attributes)
            and entity.repository.pending_restart is False
            and (not require_prereleases or entity.repository.data.show_beta is True)
            and (
                not user_id
                or not _marketplace(entity)
                or entity.marketplace.warning_accepted(user_id) is True
            )
            and _supports_install(hass, entity, state)
            and _tagged(entity)
            and state.attributes.get("installed_version") == entity.installed_version
            and Version(_installed(hass)) == Version(entity.installed_version)
        )
    except Exception:  # noqa: BLE001 - the optional provider can be unavailable
        return False


def _review(hass, installed, latest, entity, *, downgrade=False):
    """Check a single release against the current provider's decision."""

    def result(status):
        return UpdateInfo(
            installed,
            latest,
            entity.entity_id if entity else None,
            status,
            status in ("available", "downgrade"),
        )

    if entity is None:
        return result("unmanaged")
    repo = entity.repository
    data = repo.data
    state = hass.states.get(entity.entity_id)
    if not state or state.state not in (STATE_ON, STATE_OFF):
        return result("unavailable")
    attrs = state.attributes
    if _busy(hass, entity, attrs):
        return result("busy")
    if repo.pending_restart is not False:
        return result("pending_restart")
    if (
        not installed
        or not latest
        or not _tagged(entity)
        or latest == getattr(data, "default_branch", None)
        or attrs.get("installed_version") != entity.installed_version
        or Version(installed) != Version(entity.installed_version)
    ):
        return result("blocked")
    if downgrade and Version(latest) >= Version(installed):
        return result("blocked")
    if not downgrade and Version(latest) <= Version(installed):
        return result("current")
    if Version(latest).is_prerelease and data.show_beta is not True:
        return result("prerelease")
    if (
        not _version(entity.latest_version)
        or (not downgrade and latest != entity.latest_version)
        or attrs.get("latest_version") != entity.latest_version
        or type(data.published_tags) is not list
        or latest not in data.published_tags
    ):
        return result("pending_hacs")
    path = "releases/tag" if _marketplace(entity) else "releases"
    if (
        (not downgrade and state.state != STATE_ON)
        or attrs.get("skipped_version") is not None
        or entity.release_url
        != f"https://github.com/{data.full_name}/{path}/{entity.latest_version}"
        or attrs.get("release_url") != entity.release_url
        or not _supports_install(hass, entity, state)
    ):
        return result("blocked")
    return result("downgrade" if downgrade else "available")


async def check(hass: HomeAssistant) -> UpdateInfo:
    """Only invoked by the explicit administrator check, never by setup or polling."""
    installed = latest = None
    if not admin_id():
        return UpdateInfo(None, None, None, "blocked")
    try:
        installed = _installed(hass)
        tags = await _public_tags()
    except Exception:  # noqa: BLE001 - do not disclose transport or response details
        return UpdateInfo(installed, None, None, "refresh_failed")
    if not tags:
        return UpdateInfo(installed, None, None, "unavailable")
    try:
        latest = tags[0]
        entity = _bound_entity(hass)
        if entity and entity.repository.data.show_beta is not True:
            latest = next(
                (tag for tag in tags if not Version(tag).is_prerelease), latest
            )
        return _review(hass, installed, latest, entity)
    except Exception:  # noqa: BLE001 - unsupported HACS release or incomplete binding
        return UpdateInfo(installed, latest, None, "unavailable")


async def previous(hass: HomeAssistant) -> list[UpdateInfo]:
    """Offer only older versions published by GitHub and listed by the provider."""
    user = admin_id()
    if not user or not managed(hass):
        return []
    try:
        tags = await _public_tags()
        if user != admin_id():
            return []
        installed = _installed(hass)
        entity = _bound_entity(hass)
        options = [
            _review(hass, installed, tag, entity, downgrade=True) for tag in tags
        ]
        return [item for item in options if item.can_install]
    except Exception:  # noqa: BLE001 - never surface metadata or HACS errors
        return []


async def _dispatch(hass, user_id, entity, tag):
    """One shared lock, exact version and authenticated admin context. No restart."""
    if hass.data.get(_INSTALLING) or (
        _marketplace(entity)
        and entity.marketplace.warning_accepted(user_id) is not True
    ):
        return False
    hass.data[_INSTALLING] = True
    try:
        await hass.services.async_call(
            "update",
            "install",
            {"entity_id": entity.entity_id, "version": tag},
            context=Context(user_id=user_id),
            blocking=True,
        )
        return _bound_entity(hass) is entity and entity.installed_version == tag
    finally:
        hass.data.pop(_INSTALLING, None)


async def install(hass: HomeAssistant, info: UpdateInfo) -> bool:
    """Revalidate and ask HA to install exactly the reviewed release."""
    user_id = admin_id()
    if (
        not user_id
        or type(info) is not UpdateInfo
        or info.can_install is not True
        or hass.data.get(_INSTALLING)
    ):
        return False
    try:
        entity = _bound_entity(hass)
        older = info.status == "downgrade"
        if (
            entity is None
            or not _version(info.latest)
            or not info.latest.startswith("v")
            or _review(hass, _installed(hass), info.latest, entity, downgrade=older)
            != info
        ):
            return False
        if older:
            from . import auto_update

            if auto_update.enabled(hass):
                return False
        return await _dispatch(hass, user_id, entity, info.latest)
    except Exception:  # noqa: BLE001 - HACS errors can contain sensitive data
        return False


async def auto_install(hass: HomeAssistant, user_id: str) -> bool:
    """Use only the current provider offer within the approved release channel."""
    from . import auto_update

    if (
        type(user_id) is not str
        or not user_id
        or not auto_update.approved(hass, user_id)
    ):
        return False
    try:
        entity = _bound_entity(hass)
        if entity is None:
            return False
        repo = entity.repository
        tag = _version(entity.latest_version)
        minimum = _version(repo.repository_manifest.homeassistant)
        if (
            not tag
            or not tag.startswith("v")
            or not minimum
            or Version(CORE_VERSION) < Version(minimum)
            or (repo.can_install if _marketplace(entity) else repo.can_download)
            is not True
            or not _review(hass, _installed(hass), tag, entity).can_install
        ):
            return False
        if Version(tag).is_prerelease:
            if (
                not auto_update.includes_prereleases(hass)
                or repo.data.show_beta is not True
                or repo.data.prerelease != tag
            ):
                return False
        elif tag != repo.data.last_version or tag == repo.data.prerelease:
            return False
        # The scheduler verifies the active admin immediately before calling.
        # Keep validation synchronous through acquiring the installation lock.
        return await _dispatch(hass, user_id, entity, tag)
    except Exception:  # noqa: BLE001 - private provider data never enters logs
        return False
