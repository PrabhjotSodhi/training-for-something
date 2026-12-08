"""Browser consent and token rotation for manifest-declared sign-in sources."""

import base64
import hashlib
import json
import re
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import quote_plus, urlencode, urlsplit

from tfs import config, password_store
from tfs.connectors.core import runner
from tfs.connectors.core.contract import parse_iso_time, to_utc_text


class ReconnectError(ValueError):
    """The provider rejected the credentials needed for another sync."""


def _endpoint(url: str) -> str:
    if not isinstance(url, str) or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        raise ValueError("Sign-in needs an HTTPS provider endpoint.")
    return url


REJECTED = "The provider rejected sign-in. Check your app details and reconnect."


def _request(
    method: str,
    url: str,
    headers: dict,
    body: bytes | None = None,
    envelope: str | None = None,
    reconnect: tuple = (),
) -> dict:
    status, _, raw = runner.http_request(
        method, _endpoint(url), {"User-Agent": "TFS"} | headers, body
    )
    try:
        reply = json.loads(raw)
    except ValueError:
        reply = None
    if envelope and status == 200 and isinstance(reply, dict):
        # Some providers answer HTTP 200 and report their own status beside the reply.
        code = reply.get("status")
        if code in reconnect:
            raise ReconnectError(REJECTED)
        status, reply = (200 if code == 0 else code, reply.get(envelope))
    if status in (401, 403) or (
        status == 400
        and isinstance(reply, dict)
        and reply.get("error") in ("invalid_grant", "invalid_client")
    ):
        raise ReconnectError(REJECTED)
    if status not in (200, 201) or not isinstance(reply, dict):
        raise ValueError(
            f"The provider could not complete sign-in (HTTP {status}). Try again later."
        )
    return reply


def _client(spec: dict, answers: dict, registration: str | None, redirect: str) -> dict:
    if spec["client_type"] == "own_app":
        client = {key: answers.get(key, "").strip() for key in ("client_id", "client_secret")}
        if not all(client.values()):
            raise ValueError("Enter your app's client ID and secret.")
        return client
    if "client_id" in spec:
        return {"client_id": spec["client_id"]}
    settings = {
        "client_name": "Training For Something",
        "redirect_uris": [redirect],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "scope": " ".join(spec["scopes"]),
        "token_endpoint_auth_method": "none",
    }
    if not registration:
        raise ValueError("The provider did not supply a registration endpoint.")
    reply = _request(
        "POST", registration, {"Content-Type": "application/json"}, json.dumps(settings).encode()
    )
    if not isinstance(reply.get("client_id"), str) or not reply["client_id"]:
        raise ValueError("The provider did not return a client ID.")
    return {"client_id": reply["client_id"]}


def _exchange(spec: dict, url: str, client: dict, grant: dict, now: datetime) -> dict:
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    grant = spec.get("token_fields", {}) | grant
    if spec.get("token_auth") == "client_secret_basic":
        pair = ":".join(quote_plus(client[key]) for key in ("client_id", "client_secret"))
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    else:
        grant = grant | client
    reply = _request(
        "POST",
        url,
        headers,
        urlencode(grant).encode(),
        spec.get("token_envelope"),
        tuple(spec.get("reconnect_statuses", ())),
    )
    try:
        access = reply["access_token"]
        refresh = reply.get("refresh_token", grant.get("refresh_token"))
        if not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._~+/\-]+=*", access):
            raise ValueError
        if refresh is None and not spec.get("long_lived_token"):
            raise ValueError
        if refresh is not None and (not isinstance(refresh, str) or not refresh):
            raise ValueError
        lifetime = int(reply["expires_in"])
        if lifetime <= 0:
            raise ValueError
        expiry = now + timedelta(seconds=lifetime)
    except (KeyError, ValueError, TypeError, OverflowError):
        raise ValueError(
            "The provider did not return usable offline credentials. Reconnect in setup."
        ) from None
    credentials = {**client, "access_token": access, "expires_at": to_utc_text(expiry)}
    if "x_user_id" in reply:
        # Polar names the user here, and only this ID can remove TFS from the account later.
        credentials["x_user_id"] = reply["x_user_id"]
    # Some providers grant one long-lived token with nothing to refresh it.
    return credentials | ({"refresh_token": refresh} if refresh else {}) | {"token_url": url}


def connect(name: str, spec: dict, answers: dict, authorize: Callable[[str, str], str]) -> None:
    """Register if needed, check the browser return and store the grant on this computer."""
    redirect = f"http://localhost:{config.SCREEN_PORT}/oauth/callback"
    if "discovery_url" in spec:
        metadata = _request("GET", spec["discovery_url"], {})
        auth_url = _endpoint(metadata.get("authorization_endpoint"))
        token_url = _endpoint(metadata.get("token_endpoint"))
        registration = spec.get("registration_url") or metadata.get("registration_endpoint")
    else:
        auth_url, token_url = _endpoint(spec["authorize_url"]), _endpoint(spec["token_url"])
        registration = spec.get("registration_url")
    client = _client(spec, answers, registration, redirect)
    length = spec.get("state_length", 43)
    state, verifier = secrets.token_urlsafe(length)[:length], secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = urlencode(
        {
            "client_id": client["client_id"],
            "response_type": "code",
            "scope": " ".join(spec["scopes"]),
            "redirect_uri": redirect,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        }
    )
    code = authorize(f"{auth_url}?{query}", state)
    grant = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": redirect,
    }
    password_store.update(
        f"{name}:oauth",
        lambda _: json.dumps(_exchange(spec, token_url, client, grant, datetime.now(UTC))),
    )


def access_token(name: str, spec: dict, now: str, rejected: str | None = None) -> str:
    """Return a usable access token and rotate the pair under the credential lock if needed."""
    instant = parse_iso_time(now)

    def renew(stored: str | None) -> str:
        if not stored:
            raise ReconnectError("Connect this source in setup.")
        credentials = json.loads(stored)
        if credentials["access_token"] != rejected and parse_iso_time(
            credentials["expires_at"]
        ) > instant + timedelta(seconds=30):
            return stored
        if "refresh_token" not in credentials:
            raise ReconnectError("Your sign-in has expired. Reconnect in setup.")
        client = {
            key: credentials[key] for key in ("client_id", "client_secret") if key in credentials
        }
        grant = {
            **spec.get("refresh_fields", {}),
            "grant_type": "refresh_token",
            "refresh_token": credentials["refresh_token"],
        }
        url = spec["token_url"] if "token_url" in spec else credentials["token_url"]
        return json.dumps(_exchange(spec, url, client, grant, instant))

    return json.loads(password_store.update(f"{name}:oauth", renew))["access_token"]
