"""Local Sign in with ChatGPT (OSS token-sharing flow).

Credentials never reach the UI. Registrations survive sign-out; tokens do not.
https://developers.openai.com/siwc/token-sharing-open-source/sign-in
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import ssl
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import certifi
import httpx
import jwt
from filelock import FileLock

from .. import paths
from ..llm.base import LLMError

AUTH = "https://auth.openai.com/api/accounts/authorize"
TOKEN = "https://auth.openai.com/api/accounts/oauth/token"
RESOURCE = "https://api.openai.com/v1"
SCOPE = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"
_guard = threading.RLock()
_attempt: dict[str, Any] = {"state": "idle"}


def credential_path() -> Path:
    return paths.REPO_ROOT / "data" / "connections" / "chatgpt.json"


def _lock() -> FileLock:
    p = credential_path()
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return FileLock(str(p) + ".lock", timeout=30)


def _read() -> dict[str, Any]:
    p = credential_path()
    if not p.exists():
        return {"host_id": f"urn:uuid:{uuid.uuid4()}", "accounts": {}, "active": ""}
    try:
        data = json.loads(p.read_text())
        if not isinstance(data.get("accounts"), dict):
            raise ValueError()
        return dict(data)
    except (ValueError, OSError) as e:
        raise LLMError("Cannot read the saved ChatGPT connection.") from e


def _write(data: dict[str, Any]) -> None:
    p = credential_path()
    fd, name = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd, "w") as f:
            os.chmod(name, 0o600)
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, p)
    finally:
        Path(name).unlink(missing_ok=True)


def accounts() -> dict[str, Any]:
    with _lock():
        data = _read()
    return {"active": data["active"], "accounts": [
        {"id": cid, "label": f"{a.get('email') or 'ChatGPT account'} · {cid[-8:]}",
         "connected": bool(a.get("refresh_token"))}
        for cid, a in data["accounts"].items()
    ]}


def connected() -> bool:
    with _lock():
        data = _read()
    return bool(data["accounts"].get(data["active"], {}).get("refresh_token"))


def select(client_id: str) -> None:
    with _lock():
        data = _read()
        if not data["accounts"].get(client_id, {}).get("refresh_token"):
            raise LLMError("Sign in to that ChatGPT account again first.")
        data["active"] = client_id
        _write(data)


def _post_token(form: dict[str, str]) -> dict[str, Any]:
    try:
        r = httpx.post(TOKEN, data=form, timeout=30)
        r.raise_for_status()
        body = r.json()
        if not isinstance(body, dict) or not body.get("access_token"):
            raise ValueError()
        return body
    except (httpx.HTTPError, ValueError) as e:
        # OAuth bodies can contain credentials. Never echo a response or request.
        raise LLMError("ChatGPT authorization failed. Please sign in again.") from e


def _validated_identity(tokens: dict[str, Any], client_id: str, nonce: str) -> dict[str, Any]:
    try:
        token = str(tokens["id_token"])
        key = jwt.PyJWKClient("https://auth.openai.com/.well-known/jwks.json",
                              timeout=15, ssl_context=ssl.create_default_context(
                                  cafile=certifi.where())).get_signing_key_from_jwt(token)
        identity = jwt.decode(token, key.key, algorithms=["RS256"],
                              issuer="https://auth.openai.com", audience=client_id,
                              options={"require": ["exp", "iss", "aud", "sub", "nonce"]})
        if not secrets.compare_digest(str(identity["nonce"]), nonce):
            raise ValueError()
        if "chatgpt.tokens.use.direct" not in str(tokens.get("scope", "")).split():
            raise ValueError()
        return dict(identity)
    except (jwt.PyJWTError, KeyError, ValueError) as e:
        raise LLMError("ChatGPT identity or plan permission could not be verified.") from e


def _credentials(tokens: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {**old, **{k: tokens[k] for k in (
        "access_token", "refresh_token", "id_token", "scope") if k in tokens}}
    merged["expires_at"] = time.time() + int(tokens.get("expires_in", 3600))
    if not merged.get("refresh_token"):
        raise LLMError("ChatGPT did not grant a renewable session. Please sign in again.")
    if "chatgpt.tokens.use.direct" not in str(merged.get("scope", "")).split():
        raise LLMError("Allow this app to use your ChatGPT plan before continuing.")
    return merged


def access_token(client_id: str = "") -> str:
    with _lock():  # also protects rotating refresh tokens across CLI/UI processes
        data = _read()
        cid = client_id or data["active"]
        account = data["accounts"].get(cid, {})
        if not account.get("refresh_token"):
            raise LLMError("Continue with ChatGPT on the Setup page first.")
        if account.get("expires_at", 0) < time.time() + 90:
            tokens = _post_token({"grant_type": "refresh_token", "client_id": cid,
                                  "refresh_token": account["refresh_token"],
                                  "resource": RESOURCE})
            account = _credentials(tokens, account)
            data["accounts"][cid] = account
            _write(data)
        return str(account["access_token"])


def status() -> dict[str, Any]:
    with _guard:
        return {k: _attempt.get(k, "") for k in ("state", "message", "auth_url", "account_id")}


def cancel() -> dict[str, Any]:
    with _guard:
        _attempt["state"] = "idle"
        _attempt["auth_url"] = ""
        _attempt["message"] = "Sign-in cancelled."
    return status()


def start(client_id: str = "") -> dict[str, Any]:
    global _attempt
    with _guard:
        if _attempt.get("state") == "running":
            raise LLMError("A ChatGPT sign-in is already running.")
        with _lock():
            data = _read()
            old = data["accounts"].get(client_id, {})
            if client_id and not old:
                raise LLMError("Unknown ChatGPT registration.")
            _write(data)  # persist host identity before opening the browser
        attempt = {"state": "running", "message": "Complete sign-in in your browser.",
                   "oauth_state": secrets.token_urlsafe(32), "nonce": secrets.token_urlsafe(32),
                   "verifier": secrets.token_urlsafe(64), "client_id": client_id}

        class Callback(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass  # callback URL contains an authorization code

            def do_GET(self) -> None:
                query = parse_qs(urlsplit(self.path).query)
                state = query.get("state", [""])[0]
                if urlsplit(self.path).path != "/auth/callback" or not secrets.compare_digest(
                    state, attempt["oauth_state"]
                ):
                    self.send_error(400, "Invalid callback")
                    return
                with _guard:
                    if _attempt is not attempt or attempt["state"] != "running":
                        self.send_error(400, "Sign-in expired")
                        return
                    try:
                        if query.get("error"):
                            raise LLMError("ChatGPT sign-in was declined.")
                        issued = query.get("client_id", [client_id])[0]
                        if not issued or issued == "dynamic_agent_client" or (
                            client_id and issued != client_id
                        ):
                            raise LLMError("ChatGPT returned an unexpected registration.")
                        tokens = _post_token({"grant_type": "authorization_code",
                            "client_id": issued, "code": query.get("code", [""])[0],
                            "code_verifier": attempt["verifier"],
                            "redirect_uri": redirect, "resource": RESOURCE})
                        identity = _validated_identity(tokens, issued, attempt["nonce"])
                        if old and identity["sub"] != old["subject"]:
                            raise LLMError("That account does not match the saved registration.")
                        account = _credentials(tokens, {"subject": identity["sub"],
                            "email": identity.get("email", ""), "client_id": issued})
                        with _lock():
                            saved = _read()
                            saved["accounts"][issued] = account
                            _write(saved)
                        attempt.update(state="done", message="Signed in. Test the connection.",
                                       account_id=issued)
                    except LLMError as e:
                        # Only our own sanitized messages are safe to show.
                        attempt.update(state="error", message=str(e))
                    except (OSError, ValueError, KeyError, TypeError):
                        attempt.update(state="error",
                                       message="Could not save the connection. Please try again.")
                    attempt["auth_url"] = ""
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Return to Job Pipeline to finish connecting.")

        server = HTTPServer(("127.0.0.1", 0), Callback)
        server.timeout = 0.5
        redirect = f"http://127.0.0.1:{server.server_port}/auth/callback"
        challenge = base64.urlsafe_b64encode(hashlib.sha256(
            attempt["verifier"].encode()).digest()).decode().rstrip("=")
        params = {"client_id": client_id or "dynamic_agent_client",
                  "ext_agent_host_id": data["host_id"], "response_type": "code",
                  "redirect_uri": redirect, "scope": SCOPE, "resource": RESOURCE,
                  "state": attempt["oauth_state"], "nonce": attempt["nonce"],
                  "code_challenge_method": "S256", "code_challenge": challenge}
        if client_id:
            if old.get("email"):
                params["login_hint"] = old["email"]
        else:
            params["agent_name_hint"] = "Job Pipeline"
        attempt["auth_url"] = AUTH + "?" + urlencode(params)
        _attempt = attempt

        def listen() -> None:
            try:
                deadline = time.monotonic() + 600
                while attempt["state"] == "running" and time.monotonic() < deadline:
                    server.handle_request()
                with _guard:
                    if attempt["state"] == "running":
                        attempt.update(state="error", auth_url="", message="Sign-in timed out.")
            finally:
                server.server_close()

        threading.Thread(target=listen, daemon=True).start()
    return status()


def sign_out() -> dict[str, Any]:
    confirmed = True
    with _lock():
        data = _read()
        cid = data["active"]
        account = data["accounts"].get(cid, {})
        token = account.get("refresh_token")
        if token:
            confirmed = False
            for delay in (0, 0.5, 1):
                time.sleep(delay)
                try:
                    r = httpx.post("https://auth.openai.com/api/accounts/oauth/revoke",
                        data={"token": token, "token_type_hint": "refresh_token", "client_id": cid},
                        timeout=10)
                    confirmed = r.status_code == 200
                    if confirmed or r.status_code < 500:
                        break
                except httpx.HTTPError:
                    pass
        for key in ("access_token", "refresh_token", "id_token", "expires_at", "scope"):
            account.pop(key, None)
        _write(data)
    return {"ok": True, "detail": "Signed out." if confirmed else
            "Signed out locally. Remote revocation was not confirmed; disconnect the app "
            "in ChatGPT Settings."}
