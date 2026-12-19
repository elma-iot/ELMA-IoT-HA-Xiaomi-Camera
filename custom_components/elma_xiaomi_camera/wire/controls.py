"""Typed Xiaomi Home property requests for one owner-selected camera."""

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Protocol

MODEL = "isa.camera.700sa"
MODEL_029A02 = "chuangmi.camera.029a02"
MODEL_C01A01 = "xiaomi.camera.c01a01"
_BATCH = 10
_GET = "get_properties"
_SET = "set_properties"
Value = int | bool | str


class PropertyError(Exception):
    """Controlled failure without device IDs, replies or private cloud text."""


class Transport(Protocol):
    async def miot(self, stage: str, fields: dict) -> list[dict]: ...


@dataclass(frozen=True, slots=True)
class Property:
    """A reviewed MIoT property with its exact wire domain."""

    name: str
    siid: int
    piid: int
    platform: str = "read"
    options: tuple[str, ...] = ()
    minimum: int = 0
    maximum: int = 0
    step: int = 1

    @property
    def address(self) -> tuple[int, int]:
        return self.siid, self.piid

    def accepts(self, value: object) -> bool:
        if self.name == "model":
            return type(value) is str and value in CONTROL_MODELS
        if self.name == "firmware":
            return type(value) is str and bool(
                re.fullmatch(
                    r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,4}(?:_[0-9]{1,6})?", value
                )
            )
        if self.options:
            return type(value) is int and value in self.values
        if self.maximum:
            return type(value) is int and self.minimum <= value <= self.maximum
        return type(value) is bool

    @property
    def values(self) -> range:
        return range(
            self.minimum, self.minimum + len(self.options) * self.step, self.step
        )


# Only reviewed types and names from the released isa-700sa:1 specification.
# Never use the write-only motor property or infer PTZ direction from status.
PROPERTIES = (
    Property("model", 1, 2),
    Property("firmware", 1, 4),
    Property("camera_enabled", 2, 1, "switch"),
    Property("rotation_degrees", 2, 2, "select", ("0", "90", "180", "270"), step=90),
    Property(
        "night_mode",
        2,
        3,
        "select",
        ("off", "on", "auto", "auto_color", "color", "auto_smart_color"),
    ),
    Property("timestamp_enabled", 2, 4, "switch"),
    Property("recording_mode", 2, 7, "select", ("off", "motion", "continuous")),
    Property("motion_tracking_enabled", 2, 8, "switch"),
    Property("human_tracking_enabled", 2, 10, "switch"),
    Property("ai_frame_enabled", 2, 11, "switch"),
    Property("distortion_correction_enabled", 2, 12, "switch"),
    Property("indicator_enabled", 3, 1, "switch"),
    Property("motion_detection_enabled", 5, 1, "switch"),
    Property("alarm_interval_minutes", 5, 2, "number", minimum=1, maximum=30),
    Property(
        "detection_sensitivity", 5, 3, "select", ("low", "medium", "high"), minimum=1
    ),
    Property("fill_light_brightness", 6, 11, "number", maximum=100),
    Property("fill_light_enabled", 6, 16, "switch"),
    Property("night_vision_active", 6, 17),
    Property("talk_mode", 7, 1, maximum=1),
    Property("active_favorite", 9, 2, maximum=64),
    Property("cruise_enabled", 10, 1, "switch"),
    Property("cruise_cycle_minutes", 10, 2, "number", maximum=1440),
    Property("cruise_mode", 10, 6, "select", ("panoramic", "fixed_point")),
    Property("human_detection_enabled", 13, 4, "switch"),
    Property("movement_detection_enabled", 13, 5, "switch"),
    Property("region_masking_enabled", 17, 1, "switch"),
)
_FAVORITES = Property("favorites_format", 9, 1)


def _indoor(interval_minimum: int) -> tuple[Property, ...]:
    """Common to the released v1 and v2 schemas of these two indoor cameras."""
    # Their night and recording enums run in the opposite direction to 700sa.
    return (
        Property("model", 1, 2),
        Property("firmware", 1, 4),
        Property("camera_enabled", 2, 1, "switch"),
        Property("rotation_degrees", 2, 2, "select", ("0", "180"), step=180),
        Property("night_mode", 2, 3, "select", ("on", "off", "auto")),
        Property("wdr_enabled", 2, 5, "switch"),
        Property("low_light_color_enabled", 2, 6, "switch"),
        Property("recording_mode", 2, 7, "select", ("continuous", "motion", "off")),
        Property("motion_tracking_enabled", 2, 8, "switch"),
        Property("timestamp_enabled", 2, 9, "switch"),
        Property("indicator_enabled", 3, 1, "switch"),
        Property("motion_detection_enabled", 5, 1, "switch"),
        Property(
            "alarm_interval_minutes",
            5,
            2,
            "number",
            minimum=interval_minimum,
            maximum=30,
        ),
        Property("detection_sensitivity", 5, 3, "select", ("low", "high")),
    )


_CATALOG = {
    MODEL: PROPERTIES,
    MODEL_029A02: _indoor(0),
    MODEL_C01A01: _indoor(1),
}
CONTROL_MODELS = tuple(_CATALOG)
_BY_ADDRESS = {
    model: {p.address: p for p in properties} for model, properties in _CATALOG.items()
}
_BY_ADDRESS[MODEL][_FAVORITES.address] = _FAVORITES


def _numeric_id(value: object) -> bool:
    return (
        type(value) is str
        and re.fullmatch("[1-9][0-9]{0,9}", value) is not None
        and int(value) < 0xFFFFFFFF
    )


def _lookup(model: str, row: object) -> Property | None:
    if (
        type(row) is not dict
        or type(row.get("siid")) is not int
        or type(row.get("piid")) is not int
    ):
        return None
    return _BY_ADDRESS[model].get((row["siid"], row["piid"]))


def valid_request(stage: str, fields: object, *, model: str | None = None) -> bool:
    """Check a single model's entire request, including the exact wire types."""
    if model is None:
        # The generic HTTP transport has no inventory. It restricts the wire
        # format to one complete schema. CameraControls pins the selected one.
        return any(valid_request(stage, fields, model=m) for m in CONTROL_MODELS)
    if type(model) is not str or model not in CONTROL_MODELS:
        return False
    if type(fields) is not dict or stage not in (_GET, _SET):
        return False
    write = stage == _SET
    if set(fields) != ({"params"} if write else {"params", "datasource"}):
        return False
    if not write and (
        type(fields["datasource"]) is not int or fields["datasource"] != 1
    ):
        return False
    rows = fields["params"]
    if type(rows) is not list or not 1 <= len(rows) <= (1 if write else _BATCH):
        return False
    keys = {"did", "siid", "piid"}
    if write:
        keys.add("value")
    seen = set()
    for row in rows:
        prop = _lookup(model, row)
        if prop is None or prop.name in seen or set(row) != keys:
            return False
        if prop is _FAVORITES and len(rows) != 1:
            return False
        if not _numeric_id(row["did"]) or row["did"] != rows[0]["did"]:
            return False
        if write and (prop.platform == "read" or not prop.accepts(row["value"])):
            return False
        seen.add(prop.name)
    return True


class CameraControls:
    """Serialize a camera's refreshes and explicit writes, retaining typed state only."""

    def __init__(self, service: Transport, did: str, model: str):
        if (
            type(model) is not str
            or model not in CONTROL_MODELS
            or not _numeric_id(did)
        ):
            raise PropertyError("unsupported_camera")
        self._service = service
        self._did = did
        self._model = model
        self._by_name = {p.name: p for p in self.properties}
        self._lock = asyncio.Lock()
        self._verified: dict[str, Value] = {}

    @property
    def properties(self) -> tuple[Property, ...]:
        """Keep entity metadata and transport validation on the same schema."""
        return _CATALOG[self._model]

    async def _request(self, stage: str, fields: dict) -> list[dict]:
        if not valid_request(stage, fields, model=self._model):
            raise PropertyError("invalid_request")
        return await self._service.miot(stage, fields)

    def _row(self, prop: Property) -> dict:
        return {"did": self._did, "siid": prop.siid, "piid": prop.piid}

    def _correlate(
        self, rows: object, props: tuple[Property, ...]
    ) -> dict[Property, dict]:
        """A missing read confers no capability. Reject ambiguous responses."""
        if type(rows) is not list or len(rows) > len(props):
            raise PropertyError("reply_shape")
        matched = {}
        for row in rows:
            prop = _lookup(self._model, row)
            if (
                prop not in props
                or prop in matched
                or row.get("did") != self._did
                or "aiid" in row
                or "eiid" in row
                or type(row.get("code")) is not int
            ):
                raise PropertyError("reply_mismatch")
            if row["code"] == 0:
                matched[prop] = row
            else:
                matched[prop] = None
        return {key: row for key, row in matched.items() if row is not None}

    async def _read(self, props: tuple[Property, ...]) -> dict[str, Value]:
        fields = {"params": [self._row(p) for p in props], "datasource": 1}
        rows = await self._request(_GET, fields)
        result = {}
        for prop, row in self._correlate(rows, props).items():
            if prop.name == "model" and row.get("value") != self._model:
                raise PropertyError("model_mismatch")
            if prop.accepts(row.get("value")):
                result[prop.name] = row["value"]
        return result

    async def refresh(self) -> dict[str, Value]:
        """Read-only discovery. The model comes from the matched cloud inventory."""
        async with self._lock:
            self._verified.clear()
            snapshot = {}
            for start in range(0, len(self.properties), _BATCH):
                snapshot.update(
                    await self._read(self.properties[start : start + _BATCH])
                )
                if snapshot.get("model") != self._model:
                    raise PropertyError("model_unverified")
            self._verified.update(snapshot)
            return snapshot

    async def favorite_shape(self) -> str:
        """One manual format check only. Do not export names, positions or values."""
        if self._model != MODEL:
            raise PropertyError("unsupported_camera")
        async with self._lock:
            fields = {"params": [self._row(_FAVORITES)], "datasource": 1}
            rows = await self._request(_GET, fields)
            row = self._correlate(rows, (_FAVORITES,)).get(_FAVORITES)
            if not row or type(row.get("value")) is not str:
                return "unavailable"
            raw = row["value"]
            if not raw.strip():
                return "empty"
            if len(raw) > 8192:
                return "oversize"
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError):
                return "opaque"
            if isinstance(data, list):
                if not data:
                    return "empty_array"
                if all(type(item) is dict for item in data):
                    return "record_array"
                return "array"
            if isinstance(data, dict):
                return "object" if data else "empty_object"
            return "scalar"

    async def set_property(self, name: str, value: Value) -> dict[str, Value]:
        """One explicit user change, never replayed or reported optimistically."""
        async with self._lock:
            prop = self._by_name.get(name)
            if (
                prop is None
                or prop.platform == "read"
                or name not in self._verified
                or not prop.accepts(value)
            ):
                raise PropertyError("unverified_or_invalid")
            self._verified.pop(name)
            fields = {"params": [self._row(prop) | {"value": value}]}
            rows = await self._request(_SET, fields)
            if prop not in self._correlate(rows, (prop,)):
                raise PropertyError("write_rejected")
            result = await self._read((prop,))
            if result.get(name) != value:
                raise PropertyError("unconfirmed")
            self._verified.update(result)
            return self._verified.copy()
