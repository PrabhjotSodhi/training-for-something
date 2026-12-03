"""Connect a personal WHOOP app and download its v2 collection pages."""

import base64
import hashlib
import json
import secrets as random_secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

from tfs.config import SCREEN_PORT
from tfs.connectors.core import runner
from tfs.connectors.core.contract import parse_iso_time, to_utc_text
from tfs.connectors.whoop.records import read

__all__ = ["connect", "fetch", "read", "refresh"]

_OAUTH = "https://api.prod.whoop.com/oauth/oauth2"
_API = "https://api.prod.whoop.com/developer/v2"
_PATHS = {"sleep": "activity/sleep", "recovery": "recovery", "workout": "activity/workout"}
_REDIRECT = f"http://localhost:{SCREEN_PORT}/oauth/callback"


def connect(answers: dict) -> dict:
    """Start browser sign-in or exchange the returned code for offline access."""
    client = {key: answers.get(key, "").strip() for key in ("client_id", "client_secret")}
    if not all(client.values()):
        raise ValueError("Enter the client ID and secret from your WHOOP app.")
    if "code" in answers:
        grant = {
            "grant_type": "authorization_code",
            "redirect_uri": _REDIRECT,
            "code": answers["code"],
            "code_verifier": answers["code_verifier"],
        }
        result = _tokens(client, grant, datetime.now(UTC))
        if result.get("auth_failed"):
            raise ValueError("WHOOP declined sign-in. Check your app details and run setup again.")
        return result
    state = random_secrets.token_urlsafe(32)
    verifier = random_secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client["client_id"],
            "scope": "offline read:sleep read:recovery read:workout",
            "state": state,
            "redirect_uri": _REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return {"authorize_url": f"{_OAUTH}/auth?{query}", "state": state, "code_verifier": verifier}


def refresh(secrets: dict, now: str) -> dict:
    """Replace both tokens before making the next data request."""
    client = {key: secrets[key] for key in ("client_id", "client_secret")}
    grant = {
        "grant_type": "refresh_token",
        "refresh_token": secrets["refresh_token"],
        "scope": "offline",
    }
    return _tokens(client, grant, parse_iso_time(now))


def _tokens(client: dict, grant: dict, now: datetime) -> dict:
    status, _, body = runner.http_request(
        "POST",
        f"{_OAUTH}/token",
        {"Content-Type": "application/x-www-form-urlencoded"},
        urlencode(client | grant).encode(),
    )
    if status in (401, 403) or (
        status == 400 and json.loads(body).get("error") in ("invalid_grant", "invalid_client")
    ):
        return {"auth_failed": True}
    if status != 200:
        raise ValueError(f"WHOOP token request returned status {status}. Try again later.")
    try:
        reply = json.loads(body)
        tokens = {key: reply[key] for key in ("access_token", "refresh_token")}
        if not all(isinstance(value, str) and value for value in tokens.values()):
            raise ValueError
        expiry = now + timedelta(seconds=int(reply["expires_in"]))
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError("WHOOP did not return offline access. Run setup again.") from None
    return {"oauth": client | tokens | {"expires_at": to_utc_text(expiry)}}


def fetch(cursor: dict | None, secrets: dict, out_dir: str, http, now: str) -> dict:
    """Save each nonempty page and advance the time window after all three collections finish."""
    end = parse_iso_time(now)
    start = cursor["since"] if cursor else to_utc_text(end - timedelta(days=28))
    headers = {"Authorization": f"Bearer {secrets['access_token']}"}
    result = {"files": [], "cursor": cursor, "wait_until": None, "auth_failed": False}
    files = []
    for fmt, path in _PATHS.items():
        params = {"limit": 25, "start": start, "end": now}
        seen = set()
        while True:
            status, response_headers, body = http(f"{_API}/{path}?{urlencode(params)}", headers)
            if status in (401, 403):
                return result | {"auth_failed": True}
            if status == 429:
                delay = next(
                    (v for k, v in response_headers.items() if k.lower() == "x-ratelimit-reset"), ""
                )
                wait = int(delay) if delay.isascii() and delay.isdigit() else 300
                return result | {"wait_until": to_utc_text(end + timedelta(seconds=wait))}
            if status != 200:
                raise ValueError(f"WHOOP returned status {status} for {fmt}.")
            page = json.loads(body)
            if page["records"]:
                saved = Path(out_dir) / f"{fmt}-{len(files)}.json"
                saved.write_bytes(body)
                files.append({"path": str(saved), "fmt": fmt, "ext": "json"})
            token = page.get("next_token")
            if not token:
                break
            if token in seen:
                raise ValueError("WHOOP returned the same page twice. Try syncing again.")
            seen.add(token)
            params["nextToken"] = token
    return result | {"files": files, "cursor": {"since": to_utc_text(end - timedelta(days=1))}}
