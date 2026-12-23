"""Short-lived, admin-only calibration sessions in the Home Assistant UI."""

from __future__ import annotations

import asyncio
import json
import re
import secrets
import time
from contextvars import Context
from dataclasses import dataclass, field
from functools import partial

from aiohttp import web
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.components.http import (
    KEY_HASS,
    KEY_HASS_REFRESH_TOKEN_ID,
    KEY_HASS_USER,
    HomeAssistantView,
    require_admin,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er

from . import plate_photo, plate_profiles, plate_registry, plate_store
from .const import DOMAIN
from .models import MODEL_700SA
from .plate_text import normalize

_KEY = DOMAIN + "_arrival_setup"
_LANE = ("region", "outside", "approach", "anchor")
_SLOTS = frozenset(f"vehicle_{n}" for n in range(1, 17))
_MAX_BODY = 2_401_024
_SHOT_TTL = 180
_DRAFT_TTL = 900
_HEADERS = {"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"}
_REGISTRY_EDITS = ("register", "unregister", "disable_spotlight")
_ACTIONS = {
    "list": set(),
    "status": {"camera"},
    "prepare": {"confirm"},
    "open": {"camera"},
    "watch": {"camera"},
    "slots": set(),
    "register": {"vehicle", "plate", "box", "confirm"},
    "disable_spotlight": {"vehicle", "plate", "confirm"},
    "unregister": {"vehicle", "confirm"},
    "live": {"box"},
    "pause": set(),
    "capture": set(),
    "upload": {"image"},
    "area": {"shot", "box", "direction"},
    "lane": {"shot", "boxes"},
    "locate": {"shot", "vehicle", "side", "box"},
    "accept": {"shot", "candidate"},
    "reference": {"shot", "vehicle", "side", "box"},
    "check": {"shot"},
    "remove": {"vehicle"},
    "save": set(),
    "delete": set(),
    "close": set(),
}


class SetupError(Exception):
    """Only constant, non-sensitive messages are suitable for the panel."""


def _eligible(hass, user):
    if not user.is_active or not user.is_admin:
        return
    registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state != ConfigEntryState.LOADED or "account" not in entry.data:
            continue
        for cam in entry.runtime_data.cameras:
            if cam.peer.model != MODEL_700SA or cam.hub is None:
                continue
            uid = cam.identity + "_primary"
            eid = registry.async_get_entity_id("camera", DOMAIN, uid)
            row = registry.async_get(eid) if eid else None
            if (
                not row
                or row.config_entry_id != entry.entry_id
                or row.disabled_by
                or row.unique_id != uid
                or row.platform != DOMAIN
                or not user.permissions.check_entity(eid, POLICY_READ)
                or not user.permissions.check_entity(eid, POLICY_CONTROL)
            ):
                continue
            yield eid, entry, cam


def _vehicle_entities(hass, user, draft, slots):
    """Resolve current sensor IDs after checking the live draft's camera access."""
    entities = {}
    disabled = []
    if not slots:
        return {"entities": {}}
    registry = er.async_get(hass)
    camera = registry.async_get(draft.eid)
    if not camera or not camera.config_entry_id:
        return {"entities": {}}
    for slot in slots:
        uid = f"{draft.cam.identity}_{slot}_detected"
        eid = registry.async_get_entity_id("binary_sensor", DOMAIN, uid)
        if not eid or not re.fullmatch(r"binary_sensor\.[a-z0-9_]+", eid):
            continue
        row = registry.async_get(eid)
        if (
            row
            and row.unique_id == uid
            and row.platform == DOMAIN
            and row.config_entry_id == camera.config_entry_id
            and user.permissions.check_entity(eid, POLICY_READ)
        ):
            if row.disabled_by:
                disabled.append(slot)
            else:
                entities[slot] = eid
    result = {"entities": entities}
    if disabled:
        result["disabled_slots"] = disabled
    return result


def _monitoring(entry, cam):
    selected = entry.options.get("plate_monitoring", {})
    return not isinstance(selected, dict) or cam.identity in selected


def _status(eid, entry, cam):
    reasons, can_prepare = plate_profiles.view_status(cam)
    monitoring = _monitoring(entry, cam)
    return {
        "id": eid,
        "name": cam.name,
        "quality": cam.hub.quality,
        "monitoring": monitoring,
        "fixed": not reasons,
        "reasons": reasons,
        "can_prepare": can_prepare and not monitoring,
    }


def _selected(hass, user, eid):
    for candidate, entry, cam in _eligible(hass, user):
        if candidate == eid:
            return entry, cam
    raise SetupError("Camera unavailable. Refresh the camera list.")


def _resolve(hass, user, eid, *, watch=False):
    entry, cam = _selected(hass, user, eid)
    if watch:
        selected = entry.options.get("plate_monitoring", {})
        if not isinstance(selected, dict) or cam.identity not in selected:
            raise SetupError("Camera monitoring changed. Select the camera again.")
    elif _monitoring(entry, cam):
        raise SetupError(
            "Turn off Vehicle arrivals for this camera in Configure before editing."
        )
    return cam


def _validate(data):
    if (
        type(data) is not dict
        or type(action := data.get("action")) is not str
        or action not in _ACTIONS
    ):
        raise SetupError("Unknown setup operation.")
    keys = (
        {"action"}
        if action in ("list", "open", "watch", "status")
        else {"action", "draft"}
    )
    if action == "status" and data.get("refresh") is True:
        keys.add("refresh")
    if action == "register" and "spotlight" in data:
        if type(data["spotlight"]) is not bool:
            raise SetupError("Choose whether to allow spotlight assistance.")
        keys.add("spotlight")
    if action == "register" and "create_only" in data:
        if type(data["create_only"]) is not bool:
            raise SetupError("Invalid registration request.")
        keys.add("create_only")
    if action == "prepare" and data.get("confirm") is not True:
        raise SetupError("Confirm fixed view setup first.")
    if set(data) != keys | _ACTIONS[action]:
        raise SetupError("Invalid setup request.")
    registry_edit = action in _REGISTRY_EDITS
    if registry_edit and data["confirm"] is not True:
        raise SetupError("Confirm the registration change first.")
    if "vehicle" in data and (
        type(data["vehicle"]) is not str
        or data["vehicle"] not in (plate_registry.SLOTS if registry_edit else _SLOTS)
    ):
        raise SetupError("Select a vehicle slot.")
    if action in ("register", "disable_spotlight"):
        try:
            normalize(data["plate"])
        except ValueError:
            raise SetupError(plate_registry.PLATE_HINT) from None
    if (
        "side" in data
        and data["side"] not in ("front", "rear")
        and not (action == "locate" and data["side"] == "view")
    ):
        raise SetupError("Select a vehicle reference.")
    if action in ("live", "register"):
        box = data["box"]
        if (
            type(box) is not list
            or len(box) != 4
            or not all(type(n) in (float, int) and 0 <= n <= 1 for n in box)
            or box[0] >= box[2]
            or box[1] >= box[3]
        ):
            raise SetupError("Select a valid preview area.")
    if "camera" in data and (
        type(data["camera"]) is not str or len(data["camera"]) > 256
    ):
        raise SetupError("Select a camera.")
    if action == "area" and data["direction"] not in ("down", "up", "left", "right"):
        raise SetupError(
            "Choose the direction the plate travels as the vehicle arrives."
        )
    for key in ("draft", "shot", "candidate"):
        if key in data and (
            type(data[key]) is not str or not re.fullmatch("[a-f0-9]{32}", data[key])
        ):
            raise SetupError("Selection expired. Open the camera again.")
    return action


def _complete(views):
    return set(views) in ({"view"}, {"front", "rear"})


def _with_reference(vehicles, slot, side, descriptor):
    """Validate the proposed reference and all complete slots off the HA loop."""
    from . import plate_vision

    current = vehicles.get(slot, {})
    if side == "view" or "view" in current:
        current = {}
    views = {**current, side: descriptor}
    updated = {**vehicles, slot: views}
    if _complete(views):
        try:
            plate_vision.validate_references(
                {k: v for k, v in updated.items() if _complete(v)}
            )
        except plate_vision.ReferenceIssue as exc:
            raise SetupError(exc.hint) from None
        except ValueError:
            raise SetupError(
                "Check that both views show the same plate, the front and rear look different, and this vehicle is registered only once."
            ) from None
    return updated


def _analyze(action, body, gray, lane, vehicles):
    """Run the same vision and calibration checks as the background worker."""
    from . import plate_vision

    if action == "area":
        try:
            return plate_profiles.auto_lane(gray, body["box"], body["direction"])
        except plate_profiles.AutoLaneIssue as exc:
            raise SetupError(exc.hint) from None
        except (ValueError, TypeError, IndexError):
            raise SetupError(
                "Draw one area along the path of the arriving plate."
            ) from None
    if action == "locate":
        try:
            return plate_vision.locate(gray, body["box"])
        except plate_vision.ReferenceIssue as exc:
            raise SetupError(exc.hint) from None
        except (ValueError, TypeError, IndexError):
            raise SetupError(
                "No clear plate in this area. Include one complete plate in a sharper view."
            ) from None
    if action == "lane":
        boxes = body["boxes"]
        if type(boxes) is not list or len(boxes) != 4:
            raise SetupError("Mark the lane, both zones and a fixed landmark.")
        view = dict(zip(_LANE, boxes, strict=True))
        try:
            view["scene"] = plate_profiles.scene_signature(gray, view["anchor"])
            plate_profiles.validate_lane(view)
        except (ValueError, TypeError, IndexError) as exc:
            raise SetupError(
                "Draw two separate zones inside the lane. Use a textured landmark at least 48 × 48 pixels outside the lane."
            ) from exc
        return view
    if action == "reference":
        slot = body["vehicle"]
        try:
            descriptor = plate_vision.enroll(gray, body["box"])
        except plate_vision.ReferenceIssue as exc:
            raise SetupError(exc.hint) from None
        except (ValueError, TypeError, IndexError):
            raise SetupError(
                "Draw a single box around the full plate inside the photo. Keep the bumper outside the box."
            ) from None
        return _with_reference(vehicles, slot, body["side"], descriptor)
    if not lane or not vehicles or not all(map(_complete, vehicles.values())):
        raise SetupError(
            "Mark the arrival area and confirm a reference for every vehicle first."
        )
    if not plate_profiles.scene_matches(gray, lane):
        return "The fixed landmark does not match. Check the camera angle, framing and lighting."
    match = plate_vision.match(gray, lane["region"], vehicles)
    if not match:
        return "No clear match in the search area. Check plate size, lighting and reference views."
    alias, side, _ = match
    label = alias if side == "view" else f"{alias} ({side} view)"
    return f"Matched {label}. A single photo does not trigger an arrival."


@dataclass(slots=True, repr=False)
class Draft:
    owner: tuple
    eid: str
    cam: object
    digest: str | None
    lane: dict
    vehicles: dict
    watch: bool = False
    live: plate_photo.LivePreview | None = None
    key: str = field(default_factory=lambda: secrets.token_hex(16))
    shot: str | None = None
    candidate: tuple[str, str, str, dict] | None = field(default=None, repr=False)
    gray: object = None
    timer: object = None
    expiry: object = None

    def status(self):
        return {
            "draft": self.key,
            **({"watch": True} if self.watch else {}),
            "lane": bool(self.lane),
            **{key: self.lane[key] for key in _LANE if key in self.lane},
            "saved": self.digest is not None,
            "vehicles": {name: sorted(sides) for name, sides in self.vehicles.items()},
        }

    def clear_photo(self):
        if self.timer:
            self.timer.cancel()
        self.gray = self.shot = self.timer = self.candidate = None

    def show_photo(self, gray, jpeg):
        """Replace only the temporary image. No text is retained in the draft."""
        self.clear_photo()
        self.gray = gray
        self.shot = secrets.token_hex(16)
        self.timer = asyncio.get_running_loop().call_later(
            _SHOT_TTL, self.clear_photo, context=Context()
        )
        h, w = gray.shape
        return {"shot": self.shot, "image": jpeg, "width": w, "height": h}

    def pause(self):
        if self.live is not None:
            self.live.close()
            self.live = None

    def close(self):
        self.pause()
        self.clear_photo()
        if self.expiry:
            self.expiry.cancel()
        self.expiry = None
        self.lane = {}
        self.vehicles = {}


class ArrivalView(HomeAssistantView):
    """Admin-only preview and enrollment. No public URLs or event-bus photos."""

    url = "/api/elma_xiaomi_camera/arrivals"
    name = "api:elma_xiaomi_camera:arrivals"
    requires_auth = True
    max_body_size = _MAX_BODY

    def __init__(self):
        self._drafts = {}
        self._busy = set()

    @callback
    def forget(self, cam):
        for d in tuple(self._drafts.values()):
            if d.cam is cam:
                self._drop(d)

    def _drop(self, d):
        if self._drafts.get(d.owner) is d:
            del self._drafts[d.owner]
        d.close()

    def _current(self, hass, user, d):
        try:
            if (
                self._drafts.get(d.owner) is not d
                or _resolve(hass, user, d.eid, watch=d.watch) is not d.cam
            ):
                raise SetupError("Camera settings changed. Open the camera again.")
        except SetupError:
            d.pause()
            d.clear_photo()
            raise

    async def _live(self, hass, user, d, box):
        """Return one fresh preview to its requesting administrator and session."""
        if d.live is None or d.live.closed:
            d.live = Context().run(plate_photo.LivePreview, hass, d.cam)
        reader = d.live
        try:
            gray, jpeg, plate, corners = await asyncio.create_task(
                reader.next_frame(box), context=Context()
            )
            self._current(hass, user, d)
            if d.live is not reader or reader.closed:
                raise SetupError("Preview closed. Select the camera again.")
        except asyncio.CancelledError:
            d.pause()
            raise
        except Exception:  # noqa: BLE001 - never expose OCR, camera or decoder details
            d.pause()
            raise SetupError(
                "Preview unavailable. Check the camera and try again."
            ) from None
        try:
            if normalize(plate) != plate:
                plate = None
        except ValueError:
            plate = None
        if (
            type(corners) not in (list, tuple)
            or len(corners) != 4
            or not all(
                type(point) in (list, tuple)
                and len(point) == 2
                and all(type(n) in (int, float) and 0 <= n <= 1 for n in point)
                for point in corners
            )
        ):
            corners = None
        try:
            status = plate_registry.status(d.cam)
        except ValueError:
            status = {"detected": [], "available": False}
        return {
            **d.show_photo(gray, jpeg),
            "plate": plate,
            "corners": corners,
            "detected": status["detected"],
            "available": status["available"],
            # Entity creation can finish after the registration response. Recheck
            # here so delayed creation and later renames need no extra polling.
            **_vehicle_entities(hass, user, d, status.get("slots")),
        }

    def _authorized(self, hass, user, d):
        try:
            self._current(hass, user, d)
        except SetupError:
            return False
        return True

    async def _registry(self, hass, user, d, action, data):
        """Only explicit, authorized slot requests return the private plate list."""
        authorize = partial(self._authorized, hass, user, d)
        try:
            self._current(hass, user, d)
            if action == "register":
                if d.live is None or d.live.closed:
                    raise SetupError(
                        "Start a live preview with the vehicle in view before registering."
                    )
                await plate_registry.async_register(
                    d.cam,
                    data["vehicle"],
                    data["plate"],
                    data["box"],
                    authorize,
                    preview=d.live,
                    spotlight=data.get("spotlight", False),
                    create_only=data.get("create_only", False),
                )
            elif action == "disable_spotlight":
                await plate_registry.async_disable_spotlight(
                    d.cam, data["vehicle"], data["plate"], authorize
                )
            elif action == "unregister":
                await plate_registry.async_unregister(d.cam, data["vehicle"], authorize)
            self._current(hass, user, d)
            status = plate_registry.status(d.cam)
            return {
                **status,
                **_vehicle_entities(hass, user, d, status["slots"]),
            }
        except plate_registry.RegistryError as exc:
            raise SetupError(exc.hint) from None
        except ValueError:
            raise SetupError(
                "Vehicle registration is unavailable for this camera."
            ) from None

    async def _prepare(self, hass, user, d):
        authorized = partial(self._authorized, hass, user, d)

        try:
            async with plate_store.edit_guard(hass, d.cam.identity):
                success = await plate_profiles.async_prepare(d.cam, authorized)
        except ValueError as exc:
            raise SetupError(
                "Another setup change is in progress. Check again shortly."
            ) from exc
        self._current(hass, user, d)
        if not success:
            raise SetupError(
                "Fixed view was not confirmed. Some settings may already be off. Refresh to check the camera."
            )
        return _status(d.eid, *_selected(hass, user, d.eid))

    async def _dispatch(self, hass, user, owner, data):
        action = _validate(data)
        if action == "list":
            return {
                "cameras": [
                    _status(eid, entry, cam)
                    for eid, entry, cam in _eligible(hass, user)
                ]
            }
        if action == "status":
            eid = data["camera"]
            entry, cam = _selected(hass, user, eid)
            controls = cam.controls
            # Automatic status checks consult the coordinator only. Coalesce
            # explicit device refreshes across tabs and signed-in admins.
            if (
                data.get("refresh") is True
                and controls is not None
                and not controls.pending_view_changes
                and not controls.preparing_view
                and time.monotonic() >= controls.next_view_refresh
            ):
                controls.next_view_refresh = time.monotonic() + 15
                await controls.async_refresh()
                if _selected(hass, user, eid)[1] is not cam:
                    raise SetupError("Camera changed. Refresh the camera list.")
            return _status(eid, entry, cam)
        d = self._drafts.get(owner)
        opening = action in ("open", "watch")
        if opening:
            if d is None and len(self._drafts) >= 4:
                raise SetupError("Too many open sessions. Close another setup window.")
            eid = data["camera"]
            watch = action == "watch"
            cam = _resolve(hass, user, eid, watch=watch)
            try:
                digest, profile = await plate_store.async_open(hass, cam)
            except (ValueError, OSError) as exc:
                raise SetupError(
                    "Cannot read the saved calibration. Check Home Assistant storage."
                ) from exc
            if _resolve(hass, user, eid, watch=watch) is not cam:
                raise SetupError("Camera changed. Reopen setup.")
            if owner not in self._drafts and len(self._drafts) >= 4:
                raise SetupError("Too many open sessions. Close another setup window.")
            if d:
                self._drop(d)
            lane = {key: profile[key] for key in (*_LANE, "scene")} if profile else {}
            vehicles = profile["vehicles"] if profile else {}
            if watch:
                # The read-only panel needs slot names only, never descriptors.
                vehicles = {slot: sorted(views) for slot, views in vehicles.items()}
            d = Draft(owner, eid, cam, digest, lane, vehicles, watch=watch)
            self._drafts[owner] = d
        if not d or (not opening and d.key != data["draft"]):
            raise SetupError(
                "Setup expired or opened in another tab. Select the camera again."
            )
        if action == "close":
            self._drop(d)
            return {}
        self._current(hass, user, d)
        # Passive preview traffic cannot keep an abandoned setup alive.
        if action == "live":
            return await self._live(hass, user, d, data["box"])
        if action == "slots":
            return await self._registry(hass, user, d, action, data)
        if action not in ("register", "disable_spotlight"):
            d.pause()
        if action == "pause":
            return {}
        if d.watch and not opening and action not in _REGISTRY_EDITS:
            raise SetupError(
                "Calibration is read-only. Stop monitoring before editing."
            )
        if d.expiry:
            d.expiry.cancel()
        # Do not let HA's current HTTP request (including the uploaded photo)
        # follow a timer or a shared video producer beyond the request lifetime.
        d.expiry = asyncio.get_running_loop().call_later(
            _DRAFT_TTL, self._drop, d, context=Context()
        )
        if action not in ("accept", "check", "capture"):
            d.candidate = None
        if action in _REGISTRY_EDITS:
            # A new monitoring task must never inherit the private HTTP request.
            return await asyncio.create_task(
                self._registry(hass, user, d, action, data), context=Context()
            )
        if action == "prepare":
            return await self._prepare(hass, user, d)
        if action in ("capture", "upload"):
            if action == "upload":
                d.clear_photo()
            try:
                if action == "capture":
                    gray, jpeg = await asyncio.create_task(
                        plate_photo.async_capture(
                            hass, d.cam, partial(self._current, hass, user, d)
                        ),
                        context=Context(),
                    )
                else:
                    gray, jpeg = await plate_photo.async_upload(hass, data["image"])
            except (ValueError, TimeoutError) as exc:
                message = (
                    "No fresh frame. Check the connection, wait for the camera to stop moving and try Capture still again."
                    if action == "capture"
                    else "Choose a smaller, valid JPEG photo."
                )
                raise SetupError(message) from exc
            self._current(hass, user, d)
            # Keep the previous photo and its original expiry on failed captures.
            return d.show_photo(gray, jpeg)
        if action in ("area", "lane", "locate", "accept", "reference", "check"):
            if d.gray is None or d.shot != data["shot"]:
                raise SetupError("Photo expired. Capture or choose a fresh photo.")
            if action == "accept":
                pending = d.candidate
                if pending is None or not secrets.compare_digest(
                    pending[0], data["candidate"]
                ):
                    raise SetupError("Selection changed. Find the plate again.")
                d.candidate = None
                result = await hass.async_add_executor_job(
                    _with_reference, d.vehicles, *pending[1:]
                )
            else:
                result = await hass.async_add_executor_job(
                    _analyze, action, data, d.gray, d.lane, d.vehicles
                )
            self._current(hass, user, d)
            if d.shot != data["shot"]:
                raise SetupError("Photo expired. Capture or choose a fresh photo.")
            if action in ("lane", "area"):
                d.lane = result
            elif action == "locate":
                descriptor, corners = result
                key = secrets.token_hex(16)
                d.candidate = (key, data["vehicle"], data["side"], descriptor)
                return {"candidate": key, "corners": corners}
            elif action in ("reference", "accept"):
                d.vehicles = result
                if action == "accept":
                    d.clear_photo()
            else:
                return {"message": result}
        elif action == "remove":
            d.vehicles.pop(data["vehicle"], None)
        elif action == "save":
            if (
                not d.lane
                or not d.vehicles
                or not all(map(_complete, d.vehicles.values()))
            ):
                raise SetupError(
                    "Mark the arrival area and confirm each vehicle before saving."
                )
            profile = {
                "camera": plate_profiles.camera_number(d.cam),
                "version": 1,
                **d.lane,
                "vehicles": d.vehicles,
            }
            try:
                async with plate_store.edit_guard(hass, d.cam.identity):
                    digest = await plate_store.async_save(
                        hass, d.cam, profile, d.digest
                    )
            except (OSError, ValueError) as exc:
                raise SetupError(
                    "Save failed. Check storage or reopen the latest calibration."
                ) from exc
            self._current(hass, user, d)
            d.digest = digest
            d.clear_photo()
        elif action == "delete":
            if d.digest is not None:
                try:
                    async with plate_store.edit_guard(hass, d.cam.identity):
                        await plate_store.async_delete(hass, d.cam, d.digest)
                except (OSError, ValueError) as exc:
                    raise SetupError(
                        "Delete failed. Reopen the camera and check its calibration."
                    ) from exc
                self._current(hass, user, d)
            d.clear_photo()
            d.lane = {}
            d.vehicles = {}
            d.digest = None
        return d.status()

    @require_admin
    async def post(self, request):
        user = request[KEY_HASS_USER]
        auth = request.get(KEY_HASS_REFRESH_TOKEN_ID)
        if (
            not user.is_active
            or not auth
            or request.query
            or not request.headers.get("Authorization", "").startswith("Bearer ")
            or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
            or not request.secure
            and not (
                request.remote in ("127.0.0.1", "::1")
                and re.fullmatch(
                    r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", request.host
                )
            )
        ):
            raise web.HTTPForbidden
        if (
            request.content_type not in ("application/json", "text/plain")
            or "Content-Encoding" in request.headers
            or "Transfer-Encoding" in request.headers
            or request.content_length is None
            or not 0 < request.content_length <= _MAX_BODY
        ):
            raise web.HTTPBadRequest
        hass = request.app[KEY_HASS]
        owner = (user.id, auth)
        if owner in self._busy or len(self._busy) >= 4:
            return web.json_response(
                {"error": "Another setup request is running. Try again shortly."},
                headers=_HEADERS,
            )
        self._busy.add(owner)
        try:
            async with asyncio.timeout(15):
                raw = await request.read()
            if len(raw) != request.content_length:
                raise SetupError("Incomplete request.")
            body = await hass.async_add_executor_job(json.loads, raw)
            result = await self._dispatch(hass, user, owner, body)
        except SetupError as exc:
            result = {"error": str(exc)}
        except Exception:  # noqa: BLE001 - never include media, tokens or parser errors
            result = {
                "error": "Could not complete setup. Check the camera and try again."
            }
        finally:
            self._busy.discard(owner)
        return web.json_response(result, headers=_HEADERS)


@callback
def register(hass, entry):
    """One HA view per process. An unload immediately invalidates old drafts."""
    cameras = [c for c in entry.runtime_data.cameras if c.peer.model == MODEL_700SA]
    if not cameras or getattr(hass, "http", None) is None:
        return
    view = hass.data.get(_KEY)
    if view is None:
        view = ArrivalView()
        hass.http.register_view(view)
        hass.data[_KEY] = view
    for cam in cameras:
        entry.async_on_unload(partial(view.forget, cam))
