#!/usr/bin/env python3
"""
tSmart / TCL IoT water heater probe - refresh-token edition. Runs on YOUR Mac.
Nothing secret is printed: values are shown only as lengths.

You supply (in tsmart_config.json, or typed in when asked):
  username       your tSmart login email
  refresh_token  "refreshToken" from the account/login RESPONSE in Proxyman
  token          (optional) "token" from the same response - lets us test the rest of the chain now
  client_id      the clientId=... value from the account/login URL
  user_id        (optional) userId from the login response, if there is one
  app_id         appId from the /v3/auth/refresh_tokens request

What it tests:
  A. token  -> /v3/auth/refresh_tokens -> Cognito -> AWS keys -> water heater shadow
  B. refresh_token -> new token (tries the likely renewal URLs on sg.hbr-cloud.com)
     If one works, the new token runs through A again and any new tokens are saved
     back into the config (some servers hand out a new refresh token each time).

Setup (once):
  python3 -m venv ~/tsmart && source ~/tsmart/bin/activate
  pip install requests boto3
Run:
  python3 tsmart_probe.py
Keep tsmart_config.json private - the refresh token is as good as a login.
"""
import base64
import getpass
import hashlib
import json
import sys
import time
import uuid
from pathlib import Path

import boto3
import requests

HERE = Path(__file__).resolve().parent
CFG_PATH = HERE / "tsmart_config.json"
VERSION = "v7 (20 Dec, username variants)"

# Ignore the macOS system proxy (Proxyman) so its certificate can't break our requests.
HTTP = requests.Session()
HTTP.trust_env = False

DEFAULT_CFG = {
    "username": "you@example.com",
    "refresh_token": "",
    "token": "",
    "_client_help": "client_id = the clientId=... from the account/login URL (#129) in Proxyman. "
                    "83796488 (from getUserInfo) is tried as a fallback.",
    "client_id": "",
    "client_id_fallback": "83796488",
    "user_id": "",
    "app_id": "FROM_PROXYMAN_refresh_tokens_appId",
    "lang": "en",
    "account_base": "https://sg.hbr-cloud.com",
    "_refresh_help": "Likely renewal URLs, tried in order. If Proxyman shows the real one, put it first.",
    "refresh_paths": ["/account/refreshToken"],
    "edge_base": "https://prod-edge-sgp.hbr-cloud.com",
    "headers": {"Content-Type": "application/json", "platform": "ios", "appVersion": "5.4.2"},
    "sign_modes_to_try": ["none", "md5(timestamp+nonce+token)", "md5(token+timestamp+nonce)",
                          "md5(nonce+timestamp+token)"],
    "region": "ap-southeast-1",
    "iot_endpoint": "https://a32nmtbulflf8i-ats.iot.ap-southeast-1.amazonaws.com",
    "thing_name": "FROM_PROXYMAN_things_NAME_shadow"
}

TOKEN_KEYS = ("token", "ssoToken", "accessToken", "access_token")
REFRESH_KEYS = ("refreshtoken", "refreshToken", "refresh_token")


# ---------------------------------------------------------------- helpers
def find_key(obj, *keys):
    if isinstance(obj, dict):
        for k in keys:
            if k in obj and obj[k] not in (None, ""):
                return obj[k]
        for v in obj.values():
            r = find_key(v, *keys)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_key(v, *keys)
            if r is not None:
                return r
    return None


def shape(obj):
    """Same structure, values replaced by type/length - safe to share."""
    if isinstance(obj, dict):
        return {k: shape(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [shape(v) for v in obj[:3]]
    if isinstance(obj, str):
        return f"<str {len(obj)}>" if len(obj) > 12 else obj
    return obj


def msg_of(j):
    return find_key(j, "msg", "message", "errorMsg", "error", "desc") or ""


def code_of(j):
    return find_key(j, "code", "errorCode", "status")


def jwt_expiry(tok, label):
    try:
        part = str(tok).split(".")[1]
        part += "=" * (-len(part) % 4)
        exp = json.loads(base64.urlsafe_b64decode(part)).get("exp")
        if exp:
            print(f"   {label}: JWT, expires {time.strftime('%Y-%m-%d %H:%M', time.localtime(exp))}"
                  f" ({(exp - time.time()) / 3600:.1f} h from now)")
            return
    except Exception:
        pass
    print(f"   {label}: not a JWT, {len(str(tok))} chars (expiry unknown)")


def post(cfg, url, body, token="", params=None):
    """POST, trying the sign-header guesses until the server stops complaining."""
    last = (None, {})
    for mode in cfg["sign_modes_to_try"]:
        h = {k: v for k, v in cfg["headers"].items() if not k.startswith("_")}
        if token:
            h["accessToken"] = token
        if mode != "none":
            ts, nonce = str(int(time.time() * 1000)), uuid.uuid4().hex
            parts = {"timestamp": ts, "nonce": nonce, "token": token}
            h.update({"timestamp": ts, "nonce": nonce, "sign": hashlib.md5(
                "".join(parts[p] for p in mode[4:-1].split("+")).encode()).hexdigest()})
        try:
            r = HTTP.post(url, headers=h, json=body, params=params, timeout=20)
        except requests.exceptions.SSLError:
            print("   !! SSL error: Proxyman is intercepting this script. Quit Proxyman (or turn off")
            print("      its macOS proxy) and run again.")
            return None, {}
        except requests.RequestException as e:
            print(f"   [{mode}] connection error: {e}")
            return None, {}
        try:
            j = r.json()
        except ValueError:
            j = {"_raw": f"<{len(r.text)} chars non-JSON>"}
        m = str(msg_of(j))
        print(f"   [{mode}] HTTP {r.status_code} code={code_of(j)} {m[:80]}")
        last = (r.status_code, j)
        if r.status_code in (401, 404):
            return last
        if r.status_code == 200 and not any(w in m.lower() for w in ("sign", "nonce", "illegal")):
            return last
    return last


def save_cfg(cfg):
    CFG_PATH.write_text(json.dumps(cfg, indent=2))


# ---------------------------------------------------------------- chain A
def read_heater(cfg, cid, ctok):
    print("A2) Cognito GetCredentialsForIdentity ...")
    c = boto3.client("cognito-identity", region_name=cfg["region"]).get_credentials_for_identity(
        IdentityId=cid, Logins={"cognito-identity.amazonaws.com": ctok})["Credentials"]
    print("   OK: temporary AWS keys, expire", c["Expiration"])

    print("A3) water heater shadow ...")
    iot = boto3.client("iot-data", region_name=cfg["region"], endpoint_url=cfg["iot_endpoint"],
                       aws_access_key_id=c["AccessKeyId"], aws_secret_access_key=c["SecretKey"],
                       aws_session_token=c["SessionToken"])
    shadow = json.loads(iot.get_thing_shadow(thingName=cfg["thing_name"])["payload"].read())
    rep = shadow.get("state", {}).get("reported", {})
    print("   OK. Water heater reports:")
    for k in sorted(rep):
        if not isinstance(rep[k], (dict, list)):
            print(f"     {k:28} {rep[k]}")
    out = HERE / f"shadow_{int(time.time())}.json"
    out.write_text(json.dumps(shadow, indent=2))
    print(f"   Full shadow saved to {out.name}")
    return True


def run_chain(cfg, token):
    print("\nA1) /v3/auth/refresh_tokens (token -> saasToken + Cognito) ...")
    jwt_expiry(token, "token")
    if "FROM_PROXYMAN" in cfg["app_id"] or not cfg["app_id"]:
        print("   app_id is not filled in - copy it from the refresh_tokens request body.")
        return False
    candidates = []
    for u in (cfg.get("user_id"), cfg["username"]):
        if u and u not in candidates:
            candidates.append(u)
    cid = ctok = saas = None
    for uid in candidates:
        print(f"   userId = <{len(uid)} chars, {'digits' if uid.isdigit() else 'text'}>")
        body = {"appId": cfg["app_id"], "ssoToken": token, "lang": cfg["lang"], "userId": uid}
        status, j = post(cfg, cfg["edge_base"] + "/v3/auth/refresh_tokens", body)
        saas, cid, ctok = (find_key(j, "saasToken"), find_key(j, "cognitoId"),
                           find_key(j, "cognitoToken"))
        if cid and ctok:
            print("   OK: got saasToken + Cognito tokens")
            break
        print("   Response shape:", json.dumps(shape(j)))
    if not (cid and ctok):
        print("   -> No Cognito tokens. Most likely the token is stale: copy a fresh ssoToken")
        print("      from the newest refresh_tokens request in Proxyman and run again.")
        return False
    if saas:
        jwt_expiry(saas, "saasToken")
    jwt_expiry(ctok, "cognitoToken")
    return read_heater(cfg, cid, ctok)


# ---------------------------------------------------------------- chain B
def try_refresh(cfg):
    print("\nB) renew with refresh_token (/account/refreshToken) ...")
    jwt_expiry(cfg["refresh_token"], "refresh_token")
    rt = cfg["refresh_token"]
    num = str(cfg.get("user_id") or "")
    usernames = [u for u in (cfg["username"], num, f"tclid_{num}" if num else "") if u]
    cids = [c for c in (cfg.get("client_id"), cfg.get("client_id_fallback")) if c]
    url = cfg["account_base"] + cfg["refresh_paths"][0]
    for cid in dict.fromkeys(cids):
        for uname in usernames:
            for in_body in (False, True):
                body = {"refreshToken": rt, "username": uname}
                if in_body:
                    body["clientId"] = cid
                kind = "email" if "@" in uname else ("tclid" if uname.startswith("tclid") else "account no.")
                print(f" username={kind}, clientId <{len(str(cid))} chars> in {'query+body' if in_body else 'query'}")
                status, j = post(cfg, url, body, params={"clientId": cid})
                new_tok, new_rt = find_key(j, *TOKEN_KEYS), find_key(j, *REFRESH_KEYS)
                if status == 200 and new_tok and new_tok != rt:
                    print(f"   *** RENEWED (username={kind}) ***")
                    print("   Response shape:", json.dumps(shape(j)))
                    cfg.update(token=new_tok, client_id=cid, refresh_username=uname)
                    if new_rt and new_rt != rt:
                        print("   New refresh token issued (rotating) - saved to config.")
                        cfg["refresh_token"] = new_rt
                    save_cfg(cfg)
                    jwt_expiry(new_tok, "new token")
                    return new_tok
    print("   Not renewed - send Claude these lines.")
    return None


def main():
    print("tsmart_probe", VERSION)
    if not CFG_PATH.exists():
        save_cfg(DEFAULT_CFG)
        print(f"Created {CFG_PATH.name}. Fill in username, client_id and app_id (and token if you "
              "have it), then run again. You'll be asked for the refresh token.")
        return
    cfg = {**DEFAULT_CFG, **json.loads(CFG_PATH.read_text())}
    cfg["headers"] = {**DEFAULT_CFG["headers"], **cfg.get("headers", {})}  # app headers seen in Proxyman

    if "--cognito" in sys.argv:
        print("Shortcut: start from cognitoId + cognitoToken copied from a refresh_tokens RESPONSE.")
        cid = input("cognitoId (starts ap-southeast-1:): ").strip()
        ctok = getpass.getpass("cognitoToken (hidden): ").strip()
        jwt_expiry(ctok, "cognitoToken")
        read_heater(cfg, cid, ctok)
        return
    if not cfg["refresh_token"]:
        cfg["refresh_token"] = getpass.getpass("Paste refreshToken (hidden): ").strip()
        if input("Save it in tsmart_config.json for next time? [y/N] ").lower().startswith("y"):
            save_cfg(cfg)
    if not cfg["token"]:
        cfg["token"] = getpass.getpass("Paste ssoToken from the newest refresh_tokens request "
                                       "(hidden, Enter to skip): ").strip()

    a_ok = run_chain(cfg, cfg["token"]) if cfg["token"] else False
    new_tok = try_refresh(cfg) if cfg["refresh_token"] else None
    b_ok = run_chain(cfg, new_tok) if new_tok else False

    print("\n==== Summary (send this to Claude) ====")
    print("A  token -> water heater:", "WORKS" if a_ok else "failed / skipped")
    print("B  refresh_token renewal:", "WORKS" if new_tok else "not found yet")
    print("B+A renewed token -> water heater:", "WORKS" if b_ok else "-")


if __name__ == "__main__":
    main()
