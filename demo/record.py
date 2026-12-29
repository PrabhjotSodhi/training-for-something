"""Record TFS's answers for the invented athlete as files a static site can serve.

Usage, from the repo root: uv run python -m demo.record <site folder> [--quick]

--quick asks each page once, whatever its dates. It proves the recording works but is no full demo.
"""

import http.client
import json
import re
import sys
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path
from unittest import mock
from urllib.parse import quote, unquote

from demo.seed import DAYS, FIRST_WEEK, NOW, TODAY, finish_sends, seed
from tfs import providers
from tfs.engine import dashboard_routers
from tfs.persistence.sqlite import connect
from tfs.web.overview import Overview, read_greeting, read_overview
from tfs.web.server import make_server
from tfs.web.settings import settings_reader
from tfs.web.weather import Weather

# Without a time zone the page shows the athlete's own time, wherever the visitor is.
ZONE_MARK = re.compile(r'(?<=T..:..:..)(\.\d+)?(Z|\+00:00)(?=")')
CHANGES = ["/api/overview", "/api/proposals", "/api/training"]


def _one_tool(_: Path) -> tuple[dict, set]:
    first = providers.PROVIDERS[0]
    return {tool: "found" if tool == first else None for tool in providers.ALL_TOOLS}, {first}


def _mild(_: str) -> dict:
    return {"current": {"temperature_2m": 14, "uv_index": 1}}


class Answers:
    """The running server's answers."""

    def __init__(self, port: int) -> None:
        self._origin = f"http://127.0.0.1:{port}"
        self._connection = http.client.HTTPConnection("127.0.0.1", port, timeout=60)

    def raw(self, url: str) -> bytes:
        """Return a page's bytes."""
        return self._ask("GET", url)

    def get(self, url: str) -> str:
        """Return the JSON text of an answer, with its times in the athlete's own zone."""
        text = self._ask("GET", url).decode()
        # The workout page works out the athlete's own time itself.
        return text if "/workouts/" in url else ZONE_MARK.sub("", text)

    def post(self, url: str, body: dict) -> None:
        """Send a change."""
        headers = {
            "Origin": self._origin,
            "X-TFS-Write": "1",
            "Content-Type": "application/json",
        }
        self._ask("POST", url, json.dumps(body), headers)

    def _ask(self, method: str, url: str, body: str | None = None, headers: dict | None = None):
        self._connection.request(method, url, body, headers or {})
        response = self._connection.getresponse()
        answer = response.read()
        if response.status != 200:
            raise RuntimeError(f"{method} {url} answered {response.status}: {answer[:200]}")
        return answer


@contextmanager
def _serve(db: Path) -> Iterator[Answers]:
    """Run TFS's own web server on a database."""
    weather = Weather(_mild)

    def overview() -> Overview:
        result = read_overview(db, NOW)
        result.greeting = read_greeting(db, NOW, weather)
        return result

    server = make_server(
        "127.0.0.1",
        0,
        push_handler=None,
        overview=overview,
        settings=settings_reader(db),
        routers=dashboard_routers(db, lambda: NOW, lambda job: None),
    )
    with mock.patch.object(providers, "detect", _one_tool):
        server.start()
        try:
            yield Answers(server.sock.getsockname()[1])
        finally:
            server.stop()


def _span(start: date, end: date) -> str:
    return f"?start={start}&end={end}"


def _spans(length: int, step: int, until: date) -> list[str]:
    """Spans of a number of days, stepping back from today while they end after a day."""
    ends = range(0, (TODAY - until).days + 1, step)
    return [
        _span(TODAY - timedelta(days=back + length - 1), TODAY - timedelta(days=back))
        for back in ends
    ]


def _marker(name: str) -> str:
    return f"/api/labs/marker?name={quote(name)}"


def _sleep_weeks(charts: list[dict]) -> set[str]:
    """The weeks a tap on a sleep chart's weekly bars opens."""
    weeks = set()
    for chart in charts:
        dates = [date.fromisoformat(point["date"]) for point in chart["points"]]
        step = (dates[1] - dates[0]).days if len(dates) > 1 else 1
        if step > 1:
            weeks |= {
                _span(day, day + timedelta(days=step - 1)) for day in dates if day >= FIRST_WEEK
            }
    return weeks


def _urls(answers: Answers) -> Iterator[str]:
    """Every address the dashboard reads, as far as the invented data goes."""
    yield from CHANGES
    yield from (
        "/api/profile",
        "/api/profile/plate-colour",
        "/api/settings",
        "/api/settings?check_tools=false",
        "/api/welcome",
        "/api/body",
        "/api/food",
        "/api/food/trend?days=30",
        "/api/food/recent",
        "/api/labs",
        "/api/labs/names",
        "/api/morning",
        "/api/training/recap?year=2026",
        "/api/apps/hevy/targets",
    )
    apps = json.loads(answers.get("/api/settings"))["apps"]
    yield from (f"/api/body/apps/{app['name']}" for app in apps)
    names = json.loads(answers.get("/api/labs/names"))
    yield from map(_marker, names)
    weeks = json.loads(answers.get("/api/overview"))["cards"][0]["data"]
    monday, last = date.fromisoformat(weeks["first"]), date.fromisoformat(weeks["last"])
    while monday <= last:
        week = f"/api/training/week?day={monday}"
        yield week
        for day in json.loads(answers.get(week))["days"]:
            ids = [each["workout"] for each in day["sessions"] if each.get("workout")]
            yield from (f"/api/training/workouts/{workout}" for workout in ids)
        monday += timedelta(weeks=1)
    yield from (f"/api/food?date={TODAY - timedelta(days=back)}" for back in range(30))

    long = [span for days in (30, 91, 182, 364) for span in _spans(days, days, FIRST_WEEK)]
    # One day carries over from Sleep and Heart rate to every other page.
    recent = _spans(1, 1, TODAY - timedelta(weeks=2))
    spans = [*_spans(7, 7, FIRST_WEEK), *long, *recent]
    yield from (f"{page}{span}" for page in ("/api/training", "/api/body") for span in spans)
    metrics = [tile["key"] for tile in json.loads(answers.get("/api/body"))["metrics"]]
    yield from (f"/api/body/{metric}{span}" for metric in metrics for span in spans)

    every_day = [TODAY - timedelta(days=back) for back in range(DAYS + 1)]
    for day in every_day:
        yield f"/api/body/heart_rate{_span(day, day)}"
        yield f"/api/body/heart_rate/day?date={day}"
        yield f"/api/body/sleep_asleep{_span(day, day)}"
        yield f"/api/body/sleep_asleep/night?date={day}"
        yield f"/api/body/sleep_asleep/nights{_span(day - timedelta(days=13), day)}"
    yield "/api/body/heart_rate/day"
    yield "/api/body/sleep_asleep?range=W"
    charts = [json.loads(answers.get(f"/api/body/sleep_asleep{span}")) for span in long]
    weeks = _sleep_weeks(charts)
    yield from (f"/api/body/sleep_asleep{span}" for span in weeks)
    yield from (f"/api/body/sleep_asleep/nights{span}" for span in [*spans, *weeks])


def _reports(answers: Answers) -> set[int]:
    """The uploaded files the lab results link to."""
    names = json.loads(answers.get("/api/labs/names"))
    return {
        result["upload_id"]
        for name in names
        for result in json.loads(answers.get(_marker(name)))["results"]
    }


def _write(site: Path, url: str, text: str) -> None:
    path, _, query = url.partition("?")
    file = site / path[1:] / f"{unquote(query) or 'index'}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")


def _record_change(site: Path, db: Path, action: str, drop: tuple[int, ...] = ()) -> None:
    """Save or dismiss the suggestion on a copy, and keep the answers it changes."""
    with tempfile.TemporaryDirectory(dir=db.parent) as folder:
        copy = Path(folder) / "tfs.db"
        # A plain file copy misses rows SQLite still holds in its write-ahead log.
        with closing(connect(db)) as conn:
            conn.execute("VACUUM INTO ?", (str(copy),))
        with _serve(copy) as answers:
            before = {url: answers.get(url) for url in CHANGES}
            answers.post(f"/api/proposals/1/{action}", {"drop": drop} if drop else {})
            finish_sends(copy)
            after = {url: answers.get(url) for url in CHANGES}
    changed = {url: json.loads(text) for url, text in after.items() if text != before[url]}
    _write(site, f"/api/proposals/1/{action}?{'-'.join(map(str, drop))}", json.dumps(changed))


def record(site: Path, quick: bool) -> None:
    """Seed the athlete and write the answers under site/api."""
    with tempfile.TemporaryDirectory() as folder:
        db = seed(Path(folder))
        with _serve(db) as answers:
            urls = dict.fromkeys(_urls(answers))
            if quick:
                urls = {url.partition("?")[0]: url for url in urls}.values()
            for url in urls:
                _write(site, url, answers.get(url))
            for upload in _reports(answers):
                file = site / f"api/uploads/{upload}/file.pdf"
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(answers.raw(f"/api/uploads/{upload}/file"))
        _record_change(site, db, "dismiss")
        for size in range(3):
            for drop in combinations(range(3), size):
                _record_change(site, db, "save", drop)
    _write(site, "/api/now", json.dumps(NOW.strftime("%Y-%m-%dT%H:%M:%S")))


if __name__ == "__main__":
    record(Path(sys.argv[1]), quick="--quick" in sys.argv)
