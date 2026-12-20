"""tSmart / TCL IoT cloud client.

Chain:  refreshToken --(/account/refreshToken)--> ssoToken (30 days, refresh token rotates)
        ssoToken --(/v3/auth/refresh_tokens)--> cognitoId + cognitoToken (~2 h)
        cognito --(GetCredentialsForIdentity)--> temporary AWS keys (~1 h)
        AWS keys --(SigV4, service iotdata)--> device shadow
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import hmac
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

import aiohttp

from .const import ACCOUNT_BASE, APP_HEADERS, DEFAULT_CLIENT_ID, EDGE_BASE, IOT_HOST, REGION

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=20)


class TsmartAuthError(Exception):
    """Refresh token rejected - user must paste a new one."""


class TsmartApiError(Exception):
    """Temporary failure."""


def jwt_exp(token: str) -> float:
    """Expiry (epoch seconds) of a JWT, or 0 if it can't be read."""
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        return float(json.loads(base64.urlsafe_b64decode(part)).get("exp", 0))
    except Exception:  # noqa: BLE001
        return 0.0


def _find(obj: Any, *keys: str) -> Any:
    if isinstance(obj, dict):
        for k in keys:
            if obj.get(k) not in (None, ""):
                return obj[k]
        for v in obj.values():
            r = _find(v, *keys)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find(v, *keys)
            if r is not None:
                return r
    return None


def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()


def sigv4_headers(method: str, host: str, path: str, body: bytes, creds: dict,
                  service: str = "iotdata", region: str = REGION,
                  now: dt.datetime | None = None) -> dict[str, str]:
    """AWS Signature Version 4 headers for a request with no query string."""
    now = now or dt.datetime.now(dt.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    datestamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body).hexdigest()
    canon_headers = (f"host:{host}\n"
                     f"x-amz-date:{amz_date}\n"
                     f"x-amz-security-token:{creds['SessionToken']}\n")
    signed = "host;x-amz-date;x-amz-security-token"
    canonical = "\n".join([method, path, "", canon_headers, signed, payload_hash])
    scope = f"{datestamp}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()])
    k = _hmac(("AWS4" + creds["SecretKey"]).encode(), datestamp)
    k = _hmac(_hmac(_hmac(k, region), service), "aws4_request")
    sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    return {
        "x-amz-date": amz_date,
        "x-amz-security-token": creds["SessionToken"],
        "Authorization": (f"AWS4-HMAC-SHA256 Credential={creds['AccessKeyId']}/{scope}, "
                          f"SignedHeaders={signed}, Signature={sig}"),
    }


class TsmartApi:
    """Keeps every token fresh and reads/updates the device shadow."""

    def __init__(self, session: aiohttp.ClientSession, username: str, refresh_token: str,
                 app_id: str, user_id: str = "", client_id: str = DEFAULT_CLIENT_ID,
                 thing_name: str = "", iot_host: str = IOT_HOST,
                 on_refresh_token: Callable[[str], Awaitable[None] | None] | None = None) -> None:
        self._s = session
        self.username = username
        self.refresh_token = refresh_token
        self.user_id = user_id
        self.app_id = app_id
        self.client_id = client_id
        self.thing_name = thing_name
        self.iot_host = iot_host
        self.nickname = ""
        self._saas = ""
        self._on_rt = on_refresh_token
        self._sso = ""
        self._sso_exp = 0.0
        self._cid = ""
        self._ctok = ""
        self._ctok_exp = 0.0
        self._creds: dict | None = None
        self._creds_exp = 0.0

    # ---------------------------------------------------------------- tokens
    async def _renew_sso(self) -> None:
        url = f"{ACCOUNT_BASE}/account/refreshToken"
        body = {"refreshToken": self.refresh_token, "username": self.username}
        try:
            async with self._s.post(url, params={"clientId": self.client_id}, json=body,
                                    headers=APP_HEADERS, timeout=TIMEOUT) as r:
                j = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            raise TsmartApiError(f"refreshToken request failed: {e}") from e
        token = _find(j, "token")
        new_rt = _find(j, "refreshtoken", "refreshToken")
        if not token:
            msg = _find(j, "msg", "message")
            _LOGGER.warning("tSmart refresh rejected: status=%s msg=%s", _find(j, "status", "code"), msg)
            raise TsmartAuthError(str(msg))
        self._sso, self._sso_exp = token, jwt_exp(token) or time.time() + 7 * 86400
        user = j.get("user") or {}
        # the account number and clientId come back with every renewal
        if user.get("username"):
            self.user_id = str(user["username"])
        if user.get("clientId"):
            self.client_id = str(user["clientId"])
        self.nickname = user.get("nickname") or self.nickname
        if new_rt and new_rt != self.refresh_token:
            self.refresh_token = new_rt
            if self._on_rt:
                res = self._on_rt(new_rt)
                if res is not None:
                    await res
        _LOGGER.debug("tSmart ssoToken renewed, valid until %s", time.ctime(self._sso_exp))

    async def _renew_cognito(self) -> None:
        body = {"appId": self.app_id, "ssoToken": self._sso, "lang": "en", "userId": self.user_id}
        try:
            async with self._s.post(f"{EDGE_BASE}/v3/auth/refresh_tokens", json=body,
                                    headers=APP_HEADERS, timeout=TIMEOUT) as r:
                j = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            raise TsmartApiError(f"refresh_tokens failed: {e}") from e
        cid, ctok = _find(j, "cognitoId"), _find(j, "cognitoToken")
        if not (cid and ctok):
            # ssoToken probably no longer accepted - force a renewal next time
            self._sso_exp = 0
            raise TsmartApiError(f"refresh_tokens: {_find(j, 'message', 'msg')}")
        self._cid, self._ctok = cid, ctok
        self._saas = _find(j, "saasToken") or ""
        mqtt = _find(j, "mqttEndpoint") or ""
        if "://" in mqtt:  # e.g. wss://xxxx-ats.iot.ap-southeast-1.amazonaws.com:8883
            self.iot_host = mqtt.split("://", 1)[1].split(":")[0].split("/")[0]
        self._ctok_exp = jwt_exp(ctok) or time.time() + 3600

    async def _renew_aws(self) -> None:
        body = json.dumps({"IdentityId": self._cid,
                           "Logins": {"cognito-identity.amazonaws.com": self._ctok}})
        headers = {"Content-Type": "application/x-amz-json-1.1",
                   "X-Amz-Target": "AWSCognitoIdentityService.GetCredentialsForIdentity"}
        try:
            async with self._s.post(f"https://cognito-identity.{REGION}.amazonaws.com/",
                                    data=body, headers=headers, timeout=TIMEOUT) as r:
                j = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            raise TsmartApiError(f"Cognito failed: {e}") from e
        c = j.get("Credentials")
        if not c:
            self._ctok_exp = 0
            raise TsmartApiError(f"Cognito: {j.get('message') or j.get('__type')}")
        self._creds = c
        self._creds_exp = float(c.get("Expiration") or time.time() + 3000)

    async def _ensure(self) -> dict:
        now = time.time()
        if now > self._sso_exp - 3 * 86400:       # renew ssoToken 3 days before expiry
            await self._renew_sso()
        if now > self._ctok_exp - 300:
            await self._renew_cognito()
        if not self._creds or now > self._creds_exp - 300:
            await self._renew_aws()
        return self._creds  # type: ignore[return-value]

    # ---------------------------------------------------------------- shadow
    async def _shadow(self, method: str, body: bytes = b"") -> dict:
        creds = await self._ensure()
        path = f"/things/{self.thing_name}/shadow"
        headers = sigv4_headers(method, self.iot_host, path, body, creds)
        if body:
            headers["Content-Type"] = "application/json"
        try:
            async with self._s.request(method, f"https://{self.iot_host}{path}", data=body or None,
                                       headers=headers, timeout=TIMEOUT) as r:
                text = await r.text()
                if r.status in (401, 403):
                    self._creds = None
                    raise TsmartApiError(f"shadow HTTP {r.status}: {text[:200]}")
                if r.status != 200:
                    raise TsmartApiError(f"shadow HTTP {r.status}: {text[:200]}")
                return json.loads(text)
        except (aiohttp.ClientError, TimeoutError) as e:
            raise TsmartApiError(f"shadow request failed: {e}") from e

    async def login(self) -> None:
        """Renew everything now (used by the setup form)."""
        await self._renew_sso()
        await self._renew_cognito()
        await self._renew_aws()

    async def get_things(self) -> list[dict]:
        """Devices on the account: [{'id': deviceId, 'name': nickname}]. Best effort."""
        headers = {**APP_HEADERS, "accessToken": self._saas}
        try:
            async with self._s.post(f"{EDGE_BASE}/v3/user/get_things", json={},
                                    headers=headers, timeout=TIMEOUT) as r:
                j = await r.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError, ValueError) as e:
            _LOGGER.debug("get_things failed: %s", e)
            return []
        found: list[dict] = []

        def walk(o: Any) -> None:
            if isinstance(o, dict):
                if o.get("deviceId"):
                    found.append({"id": str(o["deviceId"]),
                                  "name": o.get("nickName") or o.get("deviceName")
                                  or o.get("productName") or str(o["deviceId"])})
                    return
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(j)
        if not found:
            _LOGGER.debug("get_things returned no devices: code=%s msg=%s",
                          _find(j, "code"), _find(j, "message", "msg"))
        return found

    async def get_shadow(self) -> dict:
        return await self._shadow("GET")

    async def set_desired(self, values: dict[str, Any]) -> dict:
        """EXPERIMENTAL: writes desired state. Not yet confirmed against the app's own writes."""
        _LOGGER.debug("tSmart set desired %s", values)
        return await self._shadow("POST", json.dumps({"state": {"desired": values}}).encode())
