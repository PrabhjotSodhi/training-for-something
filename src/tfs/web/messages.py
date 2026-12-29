"""The morning message on phones: who asked for it, what it says and sending it.

The phone maker's own push service passes it on. The text is encrypted for the one phone that asked
(RFC 8291), so the service cannot read it.
"""

import base64
import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from tfs import password_store
from tfs.connectors.core.contract import to_utc_text
from tfs.persistence.sqlite import connect, transaction
from tfs.scheduling.signals import SessionResult
from tfs.web.morning import MorningCheck, read_morning
from tfs.web.proposals import Done

_CONTACT = "https://trainingforsomething.netlify.app"
_CURVE = ec.SECP256R1()
_KEY = "message_key"
_TIMEOUT_S = 10
_LIFE = timedelta(hours=6)
# A message this late is no longer about the morning.
_LAST_HOUR = 20
# Only the push services of Apple, Google, Mozilla and Microsoft, so a page cannot point TFS elsewhere.
_SERVICES = (
    "web.push.apple.com",
    "fcm.googleapis.com",
    "updates.push.services.mozilla.com",
    ".notify.windows.com",
)

logger = logging.getLogger(__name__)


class Keys(BaseModel):
    p256dh: str
    auth: str


class Phone(BaseModel):
    """What a browser gives when someone turns messages on."""

    endpoint: str
    keys: Keys


class Endpoint(BaseModel):
    endpoint: str


class PublicKey(BaseModel):
    key: str


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def _private(text: str) -> ec.EllipticCurvePrivateKey:
    return ec.derive_private_key(int.from_bytes(_unb64(text), "big"), _CURVE)


def _new_key() -> str:
    number = ec.generate_private_key(_CURVE).private_numbers().private_value
    return _b64(number.to_bytes(32, "big"))


def _signing_key() -> ec.EllipticCurvePrivateKey:
    """This TFS's own key. Phones accept messages only from the key they signed up with."""
    return _private(password_store.update(_KEY, lambda saved: saved or _new_key()))


def _derive(salt: bytes, secret: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


def encrypt(
    text: bytes, keys: Keys, *, sender: ec.EllipticCurvePrivateKey | None = None, salt: bytes = b""
) -> bytes:
    """Encrypt one message so that only the phone holding `keys` can read it (RFC 8291)."""
    sender, salt = sender or ec.generate_private_key(_CURVE), salt or os.urandom(16)
    phone, own = _unb64(keys.p256dh), _public(sender)
    shared = sender.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, phone))
    secret = _derive(_unb64(keys.auth), shared, b"WebPush: info\0" + phone + own, 32)
    key = _derive(salt, secret, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _derive(salt, secret, b"Content-Encoding: nonce\0", 12)
    head = salt + (4096).to_bytes(4, "big") + bytes([len(own)]) + own
    return head + AESGCM(key).encrypt(nonce, text + b"\2", None)


def _token(endpoint: str, key: ec.EllipticCurvePrivateKey, now: datetime) -> str:
    """Sign who sends this message (RFC 8292)."""
    parts = urlsplit(endpoint)
    claims = {
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int((now + timedelta(hours=12)).timestamp()),
        "sub": _CONTACT,
    }
    head = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    signed = f"{head}.{_b64(json.dumps(claims).encode())}"
    r, s = utils.decode_dss_signature(key.sign(signed.encode(), ec.ECDSA(hashes.SHA256())))
    return f"{signed}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def _known(endpoint: str) -> bool:
    parts = urlsplit(endpoint)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(
        host == name or (name.startswith(".") and host.endswith(name)) for name in _SERVICES
    )


def _post(phone: Phone, body: bytes, now: datetime) -> int:
    """Hand one message to the phone's push service and return its answer."""
    key = _signing_key()
    request = urllib.request.Request(  # noqa: S310 - https only, checked in _known
        phone.endpoint,
        data=body,
        headers={
            "Authorization": f"vapid t={_token(phone.endpoint, key, now)}, k={_b64(_public(key))}",
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(int(_LIFE.total_seconds())),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as response:  # noqa: S310
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def _session_title(done: SessionResult) -> str:
    if done.planned_minutes:
        return f"{done.label}: {done.minutes:.0f} of {done.planned_minutes:.0f} min"
    if done.planned_km:
        return f"{done.label}: {done.km:.1f} of {done.planned_km:.1f} km"
    return f"{done.label}: {done.avg_hr:.0f} bpm, planned {done.planned_hr:.0f}"


def _title(check: MorningCheck) -> str:
    """The number that matters most today, in a few words."""
    first = check.fired[0] if check.fired else None
    if first == "missed":
        return f"{check.missed[0].label} was missed"
    if first == "hard_session" and check.session:
        return _session_title(check.session)
    if first == "load":
        top = max(check.load, key=lambda part: part.percent)
        return f"{top.name} load is {top.percent}% above your usual week"
    night = next((each for each in check.night if each.metric == "sleep_asleep"), None)
    if night is None:
        return "Morning check"
    minutes = round(night.value * 60)
    return f"You slept {minutes // 60} h {minutes % 60:02}"


def text_for(check: MorningCheck, answer: str | None) -> dict[str, str]:
    """The message's two lines. The coach writes the question, TFS writes the rest."""
    if check.suggestion:
        lines = [line.strip() for line in (answer or "").split("```")[0].splitlines()]
        asked = next((line for line in reversed(lines) if line.endswith("?")), None)
        body = asked if asked and len(asked) <= 120 else check.suggestion.why
    elif check.problem:
        body = "Your coach could not check the plan today."
    else:
        body = check.note or "Nothing to change today."
    return {"title": _title(check), "body": body}


def send_due(db_path: Path, local_now: datetime) -> None:
    """Send today's message once, to every phone that asked for it."""
    if local_now.hour >= _LAST_HOUR:
        return
    today = local_now.date().isoformat()
    with closing(connect(db_path, "save")) as conn:
        row = conn.execute(
            "SELECT c.answer, p.resolution FROM morning_checks m"
            " LEFT JOIN coach_runs c ON c.id = m.coach_run_id"
            " LEFT JOIN pending_proposals p ON p.coach_run_id = m.coach_run_id"
            " WHERE m.local_date = ? AND m.sent_at IS NULL AND c.status IS NOT 'running'",
            (today,),
        ).fetchone()
        phones = [
            Phone(endpoint=endpoint, keys=Keys(p256dh=p256dh, auth=auth))
            for endpoint, p256dh, auth in conn.execute(
                "SELECT endpoint, p256dh, auth FROM message_phones"
            )
        ]
        # Someone who already answered on the dashboard needs no message.
        if row is None or row["resolution"] or not phones:
            return
        check = read_morning(db_path, local_now)
        text = json.dumps(text_for(check, row["answer"]), ensure_ascii=False).encode()
        # Marked first, so a crash can lose a message but never repeat one.
        with transaction(conn):
            conn.execute(
                "UPDATE morning_checks SET sent_at=? WHERE local_date=?",
                (to_utc_text(local_now), today),
            )
        reached = False
        for phone in phones:
            try:
                status = _post(phone, encrypt(text, phone.keys), local_now)
            except (OSError, ValueError) as error:
                logger.warning("A morning message was not sent (%s).", type(error).__name__)
                continue
            reached = reached or status < 300
            if status in (404, 410):
                conn.execute("DELETE FROM message_phones WHERE endpoint=?", (phone.endpoint,))
            elif status >= 300:
                logger.warning("A push service refused the morning message (%s).", status)
        if not reached:
            conn.execute("UPDATE morning_checks SET sent_at=NULL WHERE local_date=?", (today,))


def _add(db_path: Path, phone: Phone, now: datetime) -> None:
    try:
        encrypt(b"", phone.keys)
    except ValueError as error:
        raise HTTPException(422, "This phone's message keys are not valid.") from error
    if not _known(phone.endpoint):
        raise HTTPException(422, "TFS does not know this phone's message service.")
    with closing(connect(db_path, "save")) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO message_phones VALUES (?, ?, ?, ?)",
            (phone.endpoint, phone.keys.p256dh, phone.keys.auth, to_utc_text(now)),
        )


def _remove(db_path: Path, endpoint: str) -> None:
    with closing(connect(db_path, "save")) as conn:
        conn.execute("DELETE FROM message_phones WHERE endpoint=?", (endpoint,))


def messages_router(db_path: Path, now: Callable[[], datetime]) -> APIRouter:
    """Routes for the morning message switch in Settings."""
    router = APIRouter()

    @router.get("/api/messages/key")
    async def key() -> PublicKey:
        return PublicKey(key=_b64(_public(await run_in_threadpool(_signing_key))))

    @router.post("/api/messages/on")
    async def turn_on(phone: Phone) -> Done:
        await run_in_threadpool(_add, db_path, phone, now())
        return Done(ok=True)

    @router.post("/api/messages/off")
    async def turn_off(phone: Endpoint) -> Done:
        await run_in_threadpool(_remove, db_path, phone.endpoint)
        return Done(ok=True)

    return router
