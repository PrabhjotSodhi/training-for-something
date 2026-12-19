"""The temporary phone setup page on the home Wi-Fi listener."""

import base64
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache
from html import escape
from pathlib import Path
from time import monotonic
from typing import TYPE_CHECKING
from urllib.parse import quote

from fastapi.responses import HTMLResponse

if TYPE_CHECKING:
    from tfs.web.server import HomeWifi

SERVER_LIFETIME_S = 600
WIFI_CHECK_PATH = "/setup/wifi-check"


def fill_link(template: str, push_url: str, token: str, *, receipt: str = "") -> str:
    """Fill a manifest link with its encoded push address and token."""
    return (
        template.replace("{push_url}", quote(push_url, safe=""))
        .replace("{token}", quote(token, safe=""))
        .replace("{receipt}", quote(receipt, safe=""))
    )


# The Wi-Fi page is available before pairing. Bundle only the two dashboard fonts in its HTML.
@cache
def _font_faces() -> str:
    assets = Path(__file__).parent / "dashboard" / "assets"
    faces = []
    for weight in (400, 700):
        font = next(assets.glob(f"plus-jakarta-sans-latin-{weight}-normal-*.woff2"), None)
        if font:
            data = base64.b64encode(font.read_bytes()).decode("ascii")
            faces.append(
                f"@font-face{{font-family:'Plus Jakarta Sans';font-weight:{weight};"
                f"src:url(data:font/woff2;base64,{data}) format('woff2');font-display:swap}}"
            )
    return "".join(faces)


_STYLE = """
:root{--page:#f5f5f7;--card:#fff;--ink:#1c1c1e;--muted:#626268;--line:#dedee3;--goal:#ff9500;color-scheme:light dark}
@media(prefers-color-scheme:dark){:root{--page:#0a0a0b;--card:#1c1c1e;--ink:#f5f5f7;--muted:#aaaab0;--line:#38383e;--goal:#ff9f0a}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:400 16px/1.5 "Plus Jakarta Sans",system-ui,sans-serif}
main{max-width:464px;margin:auto;padding:clamp(24px,7vh,64px) 20px 40px}
.brand,.hint,.step{color:var(--muted);font-size:14px}
.brand{display:flex;align-items:center;gap:9px;font-weight:700;margin:0 0 24px}
.brand::before{content:"";width:12px;height:12px;background:var(--goal);border-radius:50%}
h1{font-size:clamp(28px,7vw,36px);line-height:1.12;letter-spacing:-.04em;margin:0 0 20px}
.card{padding:18px;background:var(--card);border:1px solid var(--line);border-radius:20px}
.card+.card{margin-top:16px}
.intro{margin-bottom:20px}
h2{font-size:21px;line-height:1.25;margin:4px 0 18px}
a.button{display:block;padding:14px 16px;border-radius:14px;background:var(--ink);color:var(--card);
font-weight:700;text-align:center;text-decoration:none}
.instruction a.button{margin:10px 0}
:focus-visible{outline:3px solid var(--goal);outline-offset:3px}
ol,ul{padding-left:24px;margin:0}
.instruction+.instruction{margin-top:16px}
.instruction::marker,.instruction strong{font-weight:700}
ul{margin-top:5px}ul li+li{margin-top:4px}
p{margin:0}.hint{margin:16px 2px 0}
"""


def _page(title: str, content: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>{escape(title)}</title><style>{_font_faces()}{_STYLE}</style></head>
<body><main><p class="brand">Training For Something</p><h1>{escape(title)}</h1>
{content}</main></body></html>"""


def render_page(
    title: str,
    buttons: list[tuple[str, str]],
    *,
    tailscale: bool = False,
    steps: list[str] | None = None,
    introduction: str = "",
) -> str:
    """Return the phone setup links with any instructions visible in order."""
    cards = [f'<p class="intro">{escape(introduction)}</p>'] if introduction else []
    for i, (label, url) in enumerate(buttons, 1):
        if not steps:
            cards.append(
                f'<div class="card"><a class="button" href="{escape(url)}">{escape(label)}</a></div>'
            )
            continue
        cards.append(
            f'<section class="card"><p class="step">Part {i} of {len(buttons)}</p>'
            f"<h2>{escape(label)}</h2>"
        )
        button = f'<a class="button" href="{escape(url)}">Add automation</a>'
        if i > 1:
            cards.append(f'{button}<p class="hint">Then repeat steps 2 to 5 above.</p></section>')
            continue
        items = []
        for index, step in enumerate(steps):
            heading, *actions = step.split("\n")
            bullets = "".join(
                f"<li>{escape(action.strip().removeprefix('- '))}</li>"
                for action in actions
                if action.strip()
            )
            notes = f"<ul>{bullets}</ul>" if bullets else ""
            items.append(
                f'<li class="instruction"><strong>{escape(heading)}</strong>'
                f'{button if index == 0 else ""}{notes}</li>'
            )
        cards.append(f'<ol>{"".join(items)}</ol></section>')
    hint = "Your computer confirms each upload when it arrives."
    if tailscale:
        hint += (
            " Tailscale automations send only while the Tailscale app is connected on your phone."
        )
    return _page(title, "".join(cards) + f'<p class="hint">{hint}</p>')


def scan_page() -> str:
    """Explain how to grant this browser dashboard access."""
    return _page(
        "Pair your phone",
        '<p class="card">On your computer, open TFS, then Settings, then <strong>Pair a phone</strong>. '
        "Scan the QR code with your phone camera.</p>"
        '<p class="hint">Already paired? Open the dashboard in the browser you paired.</p>',
    )


def removed_device_page() -> str:
    """Tell a removed Tailscale device how it gets back in."""
    return _page(
        "This device was removed",
        '<p class="card">Your computer removed this device from TFS. To use TFS here again, '
        "open Settings on your computer and choose <strong>Allow again</strong>.</p>",
    )


def ended_link_page(*, pairing: bool) -> str:
    """Offer the permanent dashboard address after a temporary link stops working."""
    title = "This pairing link is no longer valid" if pairing else "This setup link has ended"
    message = (
        "Pairing codes work once and expire after 10 minutes. For a new browser, scan a fresh "
        "code from Pair a phone in Settings on your computer."
        if pairing
        else "To continue an import, scan the current setup code on your computer."
    )
    return _page(
        title,
        f'<div class="card"><p>{message}</p><p class="hint">Already paired in this browser?</p>'
        '<a class="button" href="/">Open dashboard</a></div>',
    )


def wifi_check_page() -> str:
    """Confirm the phone reached TFS and direct the user to the current setup code."""
    return _page(
        "Your phone reached TFS",
        '<p class="card">Scan the QR code shown by <strong>python -m tfs setup</strong> on your computer '
        "to continue on this phone.</p>",
    )


@contextmanager
def show(
    wifi: "HomeWifi", code: str, page: str, on_reach: Callable[[], None]
) -> Iterator[threading.Event]:
    """Publish the page for this setup step and signal its first visit."""
    reached = publish(wifi, code, page, on_reach)
    try:
        yield reached
    finally:
        wifi.setup = None


def publish(
    wifi: "HomeWifi", code: str, page: str, on_reach: Callable[[], None] = lambda: None
) -> threading.Event:
    """Serve the page at /setup/{code} for ten minutes. The event is set on its first visit."""
    reached = threading.Event()
    lock = threading.Lock()
    expires = monotonic() + SERVER_LIFETIME_S

    def visit() -> HTMLResponse:
        with lock:
            if monotonic() >= expires:
                return HTMLResponse(
                    ended_link_page(pairing=False), 404, {"Cache-Control": "no-store"}
                )
            if not reached.is_set():
                reached.set()
                on_reach()
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})

    wifi.setup = (code, visit)
    return reached
