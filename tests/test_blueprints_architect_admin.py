# tests/test_blueprints_architect_admin.py
import json
import time

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("langgraph")

from blueprints.architect import runs  # noqa: E402
from core.db import connect  # noqa: E402
from tests.test_blueprints_architect_render import result as finished  # noqa: E402
from tests.webutil import make_settings  # noqa: E402
from web.app import create_app  # noqa: E402

AUTH = ("owner", "correct-horse-battery-staple")


@pytest.fixture
def c(tmp_path):
    app = create_app(make_settings(tmp_path, admin_user="owner", admin_password=AUTH[1]))
    client = TestClient(app, base_url="http://blueprints.localhost")
    client.conn = connect(app.state.settings.db_path)
    runs.STORE.ensure_schema(client.conn)
    return client


def test_dashboard_shows_spend_switch_and_recent_runs(c):
    rid = runs.STORE.create_run(c.conn, {}, "new", "x", time.time())
    html = c.get("/admin", auth=AUTH).text
    assert "Architect" in html and rid[:8] in html and 'action="/admin/architect/toggle"' in html


def test_the_switch_turns_new_designs_off(c):
    assert c.post("/admin/architect/toggle", auth=AUTH, headers={"origin": "http://blueprints.localhost"}, follow_redirects=False).status_code == 303
    assert not runs.STORE.is_enabled(c.conn)


def test_the_brief_carries_the_profile_and_none_of_the_visitors_words(c):
    rid = runs.STORE.create_run(c.conn, {"description": "SECRET"}, "new", "x", time.time())
    runs.STORE.finish(c.conn, rid, "passed", finished(), None, time.time())
    text = c.get(f"/admin/architect/{rid}/brief", auth=AUTH).text
    brief = json.loads(text)
    assert set(brief) == {"id", "title", "use_case", "profile"} and brief["title"] == "Name this blueprint"
    assert "SECRET" not in text and c.get(f"/admin/architect/{rid}/brief").status_code == 401


ORIGIN = {"origin": "http://blueprints.localhost"}


def done(c, listed=False, age_days=0.0, status="passed"):
    rid = runs.STORE.create_run(c.conn, {"description": "SECRET", "listed": listed}, "new", "x", time.time() - age_days * 86400)
    runs.STORE.finish(c.conn, rid, status, finished(), None, time.time())
    return rid


def test_the_history_lists_finished_designs_and_never_a_private_or_unfinished_one(c):
    assert "No finished designs yet" in c.get("/architect/history").text
    mine, open_points, private = done(c, listed=True), done(c, listed=True, status="not_ready"), done(c)
    running = runs.STORE.create_run(c.conn, {"listed": True}, "new", "y", time.time())
    r = c.get("/architect/history")
    assert mine in r.text and open_points in r.text and finished()["blueprint"]["title"] in r.text and r.headers["x-robots-tag"] == "noindex"
    assert private not in r.text and running not in r.text and "SECRET" not in r.text
    assert 'href="/architect/history">Design history</a>' in c.get("/architect").text and "/architect/history" in c.get("/").text


def test_a_history_card_draws_the_designs_own_parts(c):
    done(c, listed=True)
    page = c.get("/architect/history").text
    body = finished()["blueprint"]
    model = next(p for p in body["components"] if p["kind"] == "model")
    assert 'class="arch-small"' in page and "Step 1" not in page and model["name"][:20] in page
    assert "AI model" in page and "to answer" in page


def test_a_listed_design_is_kept_for_good_without_the_visitors_text_and_a_private_one_goes(c):
    kept, private, fresh = done(c, listed=True, age_days=400), done(c, age_days=8), done(c, listed=True)
    runs.housekeep(c.conn, time.time())
    assert runs.STORE.get_run(c.conn, private) is None
    assert "description" not in runs.STORE.get_run(c.conn, kept)["input"] and runs.STORE.get_run(c.conn, fresh)["input"]["description"] == "SECRET"
    assert c.get(f"/architect/r/{kept}").status_code == 200 and kept in c.get("/architect/history").text


def test_the_history_has_pages(c, monkeypatch):
    from web import blueprints_architect
    monkeypatch.setattr(blueprints_architect, "HISTORY_PAGE", 2)
    old, *_ = done(c, listed=True, age_days=3), done(c, listed=True, age_days=2), done(c, listed=True, age_days=1)
    first, second = c.get("/architect/history").text, c.get("/architect/history?page=2").text
    assert old not in first and "Older designs" in first and old in second and "Newer designs" in second and "Older designs" not in second


def test_the_owner_can_hide_a_design_and_show_it_again(c):
    rid = done(c, listed=True)
    assert c.post(f"/admin/architect/{rid}/hide", headers=ORIGIN).status_code == 401
    assert c.post(f"/admin/architect/{rid}/hide", auth=AUTH, headers=ORIGIN, follow_redirects=False).status_code == 303
    assert rid not in c.get("/architect/history").text and "Show to everyone" in c.get("/admin", auth=AUTH).text
    c.post(f"/admin/architect/{rid}/show", auth=AUTH, headers=ORIGIN)
    assert rid in c.get("/architect/history").text


def test_a_cross_site_switch_post_is_refused(c):
    assert c.post("/admin/architect/toggle", auth=AUTH, headers={"origin": "https://evil.example"}).status_code == 403
    assert runs.STORE.is_enabled(c.conn)
