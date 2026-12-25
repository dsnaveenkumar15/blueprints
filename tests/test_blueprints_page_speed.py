"""Pages arrive compressed and versioned files stay in the browser; private pages and live streams are never compressed."""
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.webutil import make_settings
from web.app import create_app

WEB = Path(__file__).resolve().parent.parent / "web"


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(make_settings(tmp_path)), base_url="http://blueprints.localhost", headers={"accept-encoding": "gzip"})


def test_pages_and_static_files_are_compressed(client):
    for path in ("/", "/finder", "/static/site.css?v=8"):
        r = client.get(path)
        assert r.headers["content-encoding"] == "gzip" and "accept-encoding" in r.headers["vary"].lower() and r.headers["x-frame-options"] == "DENY", path


def test_a_browser_without_gzip_gets_the_plain_page(client):
    r = client.get("/", headers={"accept-encoding": "identity"})
    assert "content-encoding" not in r.headers and "<h1" in r.text


@pytest.mark.parametrize("path", ["/admin", "/internal/control"])
def test_the_owners_pages_are_never_compressed(client, path):
    assert "content-encoding" not in client.get(path).headers


def test_a_live_stream_is_not_held_back(client):
    from blueprints.architect import runs
    from core.db import connect
    conn = connect(client.app.state.settings.db_path)
    runs.STORE.ensure_schema(conn)
    rid = runs.STORE.create_run(conn, {"phase": "design"}, "new", "x", time.time())
    for n in range(40):
        runs.STORE.add_event(conn, rid, "info", {"text": "line " * 20}, time.time())
    runs.STORE.finish(conn, rid, "failed", None, "x", time.time())
    r = client.get(f"/api/architect/runs/{rid}/events")
    assert len(r.text) > 2000 and "content-encoding" not in r.headers and r.headers["cache-control"] == "no-cache"


def test_only_versioned_files_and_fonts_stay_in_the_browser(client):
    assert client.get("/static/site.css?v=8").headers["cache-control"] == "public, max-age=604800"
    assert "cache-control" not in client.get("/static/site.css").headers and "cache-control" not in client.get("/finder").headers
    assert "cache-control" not in client.get("/static/missing.css?v=1").headers
    font = re.search(r"/static/[^\")]+\.woff2", (WEB / "static" / "themes" / "blueprints" / "theme.css").read_text(encoding="utf-8"))[0]
    assert client.get(font).headers["cache-control"] == "public, max-age=604800"
