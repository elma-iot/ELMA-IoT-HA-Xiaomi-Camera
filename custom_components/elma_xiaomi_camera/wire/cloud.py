"""Owner-initiated Xiaomi Home session for the private lab. No stored login."""

import asyncio
import base64
import binascii
import hashlib
import http.client
import json
import re
import secrets
import ssl
import time
from contextvars import ContextVar
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qsl, urlencode, urlsplit

from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
from cryptography.hazmat.primitives.ciphers import Cipher

from .consumer import REGIONS, check_destination, origin
from .session import SessionError

_AGENT = "ELMA-IoT/0.2 (personal camera integration)"
_START = "https://account.xiaomi.com/longPolling/loginUrl"
_STS = "https://sts.api.io.mi.com/sts"
_PAIR = {
    "sgp.lp.account.xiaomi.com": "sgp.account.xiaomi.com",
    "lp.account.xiaomi.com": "account.xiaomi.com",
}
_MAX_BYTES = 4 * 1024 * 1024
_INVENTORY = "/app/v2/home/device_list_page"
_GRANT = "/app/v2/device/miss_get_vendor"
_DEVICES = "/app/home/device_list"
_HOMES = "/app/v2/homeroom/gethome_merged"
_PROPERTIES = {
    "get_properties": "/app/miotspec/prop/get",
    "set_properties": "/app/miotspec/prop/set",
}
_ROUTES = {
    **_PROPERTIES,
    "inventory": _INVENTORY,
    "devices": _DEVICES,
    "homes": _HOMES,
    "grant": _GRANT,
}
_OPTIONS = {
    _DEVICES: {
        "getVirtualModel": True,
        "get_split_device": False,
        "support_smart_home": True,
    },
    _HOMES: {"fg": True, "fetch_share": True, "fetch_share_dev": True, "limit": 300},
}
AUDIT = ContextVar("cloud_audit", default=None)


class CloudError(SessionError):
    """An enumerated phase and reason only. Never include messages from the wire."""

    def __init__(self, stage, reason, category=None):
        super().__init__(stage, reason)
        self.stage, self.reason = stage, reason
        self.category = category


def _parts(url, stage):
    if (
        not isinstance(url, str)
        or not 1 <= len(url) <= 8192
        or not url.isascii()
        or not url.isprintable()
        or any(c in url for c in " #\\")
        or not url.startswith("https://")
    ):
        raise CloudError(stage, "url")
    try:
        # urlsplit caches inputs. Only cache the public endpoint, never a ticket.
        endpoint, _, query = url.partition("?")
        u = urlsplit(endpoint)._replace(query=query)
        pairs = parse_qsl(
            u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=40
        )
    except ValueError:
        raise CloudError(stage, "syntax") from None
    if (
        u.netloc != u.hostname
        or not u.netloc
        or len(pairs) != len(dict(pairs))
        or any(not k or not v.isprintable() for k, v in pairs)
    ):
        raise CloudError(stage, "authority")
    return u, dict(pairs)


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid(_value):
    raise ValueError


def _schema(raw, stage):
    try:
        data = json.loads(
            raw.removeprefix(b"&&&START&&&"),
            object_pairs_hook=_unique,
            parse_constant=_invalid,
        )
    except (ValueError, RecursionError, UnicodeError):
        raise CloudError(stage, "non_json") from None
    if not isinstance(data, dict):
        raise CloudError(stage, "shape")
    return data


def _status(value):
    return (
        str(value)
        if type(value) is int and -999999 <= value <= 999999
        else "unspecified"
    )


def _account_status(data, stage):
    if any(
        v and k.lower() in {"captchaurl", "notificationurl", "verifyurl"}
        for k, v in data.items()
    ):
        raise CloudError(stage, "challenge_required")
    code = data.get("code", 0)
    if type(code) is not int or code != 0:
        raise CloudError(stage, "api_" + _status(code))
    if data.get("sid", "xiaomiio") != "xiaomiio":
        raise CloudError(stage, "service_mismatch")


@dataclass(slots=True, repr=False)
class Challenge:
    location: str
    poll: str
    deadline: float

    @classmethod
    def parse(cls, value):
        _account_status(value, "qr")
        login, fields = _parts(value.get("loginUrl"), "qr")
        poll, pending = _parts(value.get("lp"), "qr")
        ttl = value.get("timeout")
        if (
            login.netloc != _PAIR.get(poll.netloc)
            or login.path != "/longPolling/login"
            or poll.path != "/lp/s"
            or set(pending) != {"k"}
            or not pending["k"]
            or fields.get("sid") != "xiaomiio"
            or not fields.get("ticket")
            or not re.fullmatch(r"[-a-zA-Z0-9_~./+=]{1,2048}", fields["ticket"])
            or ("ts" in fields and not fields["ts"].isdigit())
            or (
                "dc" in fields and not re.fullmatch("[a-zA-Z0-9_-]{1,16}", fields["dc"])
            )
            or set(fields) - {"sid", "ticket", "ts", "dc"}
            or type(ttl) is not int
            or not 1 <= ttl <= 600
        ):
            raise CloudError("qr", "unexpected_challenge")
        return cls(value["loginUrl"], value["lp"], time.monotonic() + min(ttl, 300))


@dataclass(slots=True, repr=False)
class Reply:
    status: int
    body: bytes
    service: str = ""
    user_id: str = ""
    alias: str = ""
    extension: str = ""


def _handoff(headers, status):
    """Read only service-scoped fields of this client's own verified STS reply."""
    values = {}
    for line in headers.get_all("Set-Cookie", []):
        name = line.partition("=")[0]
        if name not in {"userId", "cUserId", "serviceToken"}:
            continue
        parsed = SimpleCookie()
        parsed.load(line)
        if name not in parsed:
            raise CloudError("service", "cookie_format")
        value = _cookie(parsed[name].value)
        if name in values and values[name] != value:
            raise CloudError("service", "ambiguous_cookie")
        values[name] = value
    if "serviceToken" not in values:
        raise CloudError("service", "no_service_session")
    extension = ""
    extras = headers.get_all("Extension-Pragma", [])
    if extras:
        if len(extras) != 1 or len(extras[0]) > 8192:
            raise CloudError("service", "invalid_extension")
        metadata = _schema(extras[0].encode(), "service")
        extension = metadata.get("ssecurity", "")
        if type(extension) is not str or ("ssecurity" in metadata and not extension):
            raise CloudError("service", "invalid_extension")
    return Reply(
        status,
        b"",
        values["serviceToken"],
        values.get("userId", ""),
        values.get("cUserId", ""),
        extension,
    )


def _request(url, stage, timeout, *, body=None, cookies=None):
    """No proxy, redirects, cookie jar, key logging or application body logging."""
    parts, fields = _parts(url, stage)
    if stage == "qr":
        valid = (
            url.partition("?")[0] == _START
            and fields.get("sid") == "xiaomiio"
            and fields.get("callback") == _STS
            and set(fields) == {"sid", "callback", "_locale"}
        )
    elif stage == "approval":
        valid = parts.netloc in _PAIR and parts.path == "/lp/s" and set(fields) == {"k"}
    elif stage == "service":
        valid = (
            url.partition("?")[0] == _STS
            and bool(fields)
            and not any(
                k.lower()
                in (
                    "callback",
                    "redirect",
                    "redirect_uri",
                    "skipurl",
                    "url",
                    "returnurl",
                )
                or "://" in v
                for k, v in fields.items()
            )
        )
    elif stage in _ROUTES:
        valid = (
            cookies is not None
            and body is not None
            and not fields
            and parts.netloc in {urlsplit(origin(r)).netloc for r in REGIONS}
            and parts.path == _ROUTES[stage]
        )
    else:
        valid = False
    if not valid or (
        (cookies is not None or body is not None) and stage not in _ROUTES
    ):
        raise CloudError(stage, "destination_denied")
    headers = {
        "User-Agent": _AGENT,
        "Accept": "*/*",
        "Accept-Encoding": "identity",
        "Connection": "close",
    }
    if cookies:
        headers["Cookie"] = cookies
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    client = http.client.HTTPSConnection(
        parts.netloc, 443, timeout=timeout, context=context
    )
    try:
        client.set_debuglevel(0)
        if audit := AUDIT.get():
            audit("request", phase=stage, host=parts.netloc)
        client.request(
            "GET" if body is None else "POST",
            parts.path + ("?" + parts.query if parts.query else ""),
            body=body,
            headers=headers,
        )
        response = client.getresponse()
        status = response.status
        if audit:
            audit("response", phase=stage, status=status)
        if stage == "service" and status in (200, 302, 303):
            return _handoff(response.headers, status)
        if status != 200:
            raise CloudError(stage, "http_" + _status(status))
        limit = _MAX_BYTES if stage in ("inventory", "devices", "homes") else 64 * 1024
        data = response.read(limit + 1)
        if len(data) > limit:
            raise CloudError(stage, "limit")
        return Reply(status, data)
    except TimeoutError:
        raise CloudError(stage, "timeout") from None
    except (http.client.HTTPException, OSError, CookieError, UnicodeError):
        raise CloudError(stage, "transport") from None
    finally:
        client.close()


def _b64(data):
    return base64.b64encode(data).decode("ascii")


def _crypt(data, key):
    # Interoperability with Xiaomi's existing application envelope over verified TLS.
    stream = Cipher(ARC4(key), None).encryptor()
    stream.update(bytes(1024))
    return stream.update(data) + stream.finalize()


def _form(path, params, secret):
    nonce = secrets.token_bytes(8) + (int(time.time()) // 60).to_bytes(4, "big")
    key = hashlib.sha256(secret + nonce).digest()

    def sign(fields):
        parts = [
            "POST",
            path.removeprefix("/app"),
            *(k + "=" + v for k, v in fields.items()),
            _b64(key),
        ]
        return _b64(
            hashlib.sha1("&".join(parts).encode(), usedforsecurity=False).digest()
        )

    fields = {
        "data": json.dumps(
            params, separators=(",", ":"), ensure_ascii=True, sort_keys=path == _GRANT
        )
    }
    fields["rc4_hash__"] = sign(fields)
    encoded = {k: _b64(_crypt(v.encode(), key)) for k, v in fields.items()}
    encoded.update(signature=sign(encoded), _nonce=_b64(nonce))
    return urlencode(sorted(encoded.items())).encode("ascii"), key


def _category(message):
    """Map known vendor wording into fixed classes without retaining arbitrary text."""
    if not isinstance(message, str):
        return "absent"
    value = message[:512].lower()
    for label, phrases in (
        ("vendor_unavailable", ("no available vendor support",)),
        ("device_rpc", ("rpc response code error", "rpc timeout")),
        ("offline", ("device offline", "device is offline", "设备离线")),
        (
            "device_missing",
            (
                "device not exist",
                "device does not exist",
                "device not found",
                "no such device",
                "设备不存在",
            ),
        ),
        (
            "access",
            (
                "permission",
                "not authorized",
                "not authorised",
                "forbidden",
                "not owner",
                "无权限",
                "没有权限",
            ),
        ),
        ("parameter", ("parameter", "invalid param", "param error", "参数错误")),
        ("signature", ("invalid signature", "signature error", "签名错误")),
        (
            "session",
            ("invalid session", "unauthorized", "login required", "please login"),
        ),
        ("throttle", ("too many requests", "rate limit", "too frequent")),
    ):
        if any(p in value for p in phrases):
            return label
    return "unclassified"


def _unpack(raw, key, stage):
    # Xiaomi can send plaintext API errors. Never accept plaintext success.
    plain = raw.lstrip().startswith(b"{")
    try:
        data = (
            raw if plain else _crypt(base64.b64decode(raw.strip(), validate=True), key)
        )
    except (ValueError, binascii.Error):
        raise CloudError(stage, "envelope") from None
    payload = _schema(data, stage)
    code = payload.get("code")
    if audit := AUDIT.get():
        audit(
            "api_result",
            phase=stage,
            envelope="plain" if plain else "decoded",
            code=_status(code),
            category=_category(payload.get("message")) if code != 0 else "none",
        )
    if type(code) is not int or code != 0:
        raise CloudError(
            stage, "api_" + _status(code), _category(payload.get("message"))
        )
    expected = list if stage in _PROPERTIES else dict
    if plain or type(payload.get("result")) is not expected:
        raise CloudError(stage, "unprotected_or_invalid")
    return payload["result"]


def new_challenge():
    query = urlencode({"sid": "xiaomiio", "callback": _STS, "_locale": "en_US"})
    reply = _request(_START + "?" + query, "qr", 10)
    return Challenge.parse(_schema(reply.body, "qr"))


def _cookie(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z0-9_.~+/=%:@-]{1,8192}", value
    ):
        raise CloudError("service", "credential_shape")
    return value


def wait_for_approval(challenge, region, cancel):
    """Only the validated, one-use Xiaomi polling URL receives the poll request."""
    origin(region)
    if challenge.deadline <= time.monotonic() or not challenge.poll:
        raise CloudError("approval", "expired")
    poll, challenge.poll, challenge.location = challenge.poll, "", ""
    while not cancel.is_set():
        remaining = challenge.deadline - time.monotonic()
        if remaining <= 0:
            raise CloudError("approval", "expired")
        try:
            answer = _request(poll, "approval", min(remaining, 22))
        except CloudError as exc:
            if exc.reason != "timeout":
                raise
            continue
        if cancel.is_set() or time.monotonic() >= challenge.deadline:
            raise CloudError("approval", "cancelled_or_expired")
        data = _schema(answer.body, "approval")
        _account_status(data, "approval")
        if not data.get("location"):
            raise CloudError("approval", "api_" + _status(data.get("code")))
        try:
            secret = base64.b64decode(data.get("ssecurity", ""), validate=True)
        except (ValueError, TypeError):
            raise CloudError("approval", "session_format") from None
        if not 8 <= len(secret) <= 128:
            raise CloudError("approval", "session_format")
        owner = _cookie(str(data.get("userId", "")))
        if not owner.isdigit():
            raise CloudError("approval", "identity")
        user = _cookie(data["cUserId"]) if data.get("cUserId") else None
        location = data["location"]
        del data, answer
        _, fields = _parts(location, "service")
        if (
            fields.get("sid", "xiaomiio") != "xiaomiio"
            or fields.get("userId", owner) != owner
        ):
            raise CloudError("service", "identity")
        remaining = challenge.deadline - time.monotonic()
        if cancel.is_set() or remaining <= 0:
            raise CloudError("service", "cancelled_or_expired")
        reply = _request(location, "service", min(remaining, 10))
        if cancel.is_set() or time.monotonic() >= challenge.deadline:
            raise CloudError("service", "cancelled_or_expired")
        if not reply.service:
            raise CloudError("service", "no_service_session")
        if reply.user_id and reply.user_id != owner:
            raise CloudError("service", "identity")
        if reply.extension:
            try:
                issued = base64.b64decode(reply.extension, validate=True)
            except (ValueError, TypeError):
                raise CloudError("service", "session_format") from None
            if not 8 <= len(issued) <= 128:
                raise CloudError("service", "session_format")
            secret = issued
        if audit := AUDIT.get():
            audit(
                "context",
                identity_confirmed=bool(reply.user_id),
                alias_source="service"
                if reply.alias
                else ("approval" if user else "absent"),
                signing_source="service" if reply.extension else "approval",
            )
        user = reply.alias or user
        cookie = (
            "userId="
            + owner
            + ("; cUserId=" + user if user else "")
            + "; serviceToken="
            + _cookie(reply.service)
        )
        return Service(region, cookie, secret, time.monotonic() + 900, owner)
    raise CloudError("approval", "cancelled")


@dataclass(slots=True, repr=False)
class Service:
    """Regional service for inventory, per-camera grants and reviewed properties."""

    region: str
    _cookie: str
    _secret: bytes
    deadline: float
    _owner: str = ""

    def close(self):
        self._secret = b""
        self._cookie = ""
        self.deadline = 0
        self._owner = ""

    async def call(self, url, fields, *, allow_favorite=False):
        check_destination(url, self.region)
        if not self._cookie or not self._secret or time.monotonic() >= self.deadline:
            self.close()
            raise CloudError("service", "expired")
        path = urlsplit(url).path
        stage = next(stage for stage, route in _ROUTES.items() if route == path)
        if type(fields) is not dict:
            raise CloudError(stage, "invalid_parameters")
        if stage in _PROPERTIES:
            from .controls import valid_request

            if not valid_request(stage, fields, allow_favorite=allow_favorite):
                raise CloudError(stage, "invalid_parameters")
        if path in _OPTIONS and (
            fields != _OPTIONS[path]
            or any(type(v) is not type(_OPTIONS[path][k]) for k, v in fields.items())
        ):
            raise CloudError(stage, "invalid_parameters")
        if stage == "inventory" and fields:
            dids = fields.get("dids")
            if (
                type(dids) is not list
                or not 1 <= len(dids) <= 2
                or any(
                    type(d) is not str
                    or not re.fullmatch(r"[1-9][0-9]{0,9}", d)
                    or int(d) >= 0xFFFFFFFF
                    for d in dids
                )
                or len(set(dids)) != len(dids)
                or set(fields) != {"limit", "get_split_device", "dids"}
                or fields["limit"] != 200
                or fields["get_split_device"] is not True
            ):
                raise CloudError(stage, "invalid_parameters")
        if stage == "grant" and (
            set(fields) != {"did", "app_pubkey", "support_vendors"}
            or type(fields["did"]) is not str
            or type(fields["app_pubkey"]) is not str
            or not re.fullmatch("[0-9]{1,20}", fields["did"])
            or not re.fullmatch("[0-9a-f]{64}", fields["app_pubkey"])
            or fields["support_vendors"] != "TUTK_CS2_MTP"
        ):
            raise CloudError(stage, "invalid_parameters")
        body, key = _form(path, fields, self._secret)
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            self.close()
            raise CloudError("service", "expired")
        reply = await asyncio.to_thread(
            _request, url, stage, min(remaining, 12), body=body, cookies=self._cookie
        )
        if not self._cookie or time.monotonic() >= self.deadline:
            self.close()
            raise CloudError("service", "expired")
        return _unpack(reply.body, key, stage)

    async def inventory(self, dids=None):
        fields = (
            {}
            if dids is None
            else {"limit": 200, "get_split_device": True, "dids": list(dids)}
        )
        return await self.call(origin(self.region) + _INVENTORY, fields)

    async def devices(self):
        return await self.call(origin(self.region) + _DEVICES, dict(_OPTIONS[_DEVICES]))

    async def homes(self):
        return await self.call(origin(self.region) + _HOMES, dict(_OPTIONS[_HOMES]))

    async def miot(
        self, stage: str, fields: dict, *, allow_favorite=False
    ) -> list[dict]:
        """Keep MIoT property calls on the account's exact regional origin."""
        if stage not in _PROPERTIES:
            raise CloudError("properties", "operation_denied")
        if allow_favorite is True:
            return await self.call(
                origin(self.region) + _PROPERTIES[stage], fields, allow_favorite=True
            )
        return await self.call(origin(self.region) + _PROPERTIES[stage], fields)
