# tests/test_blueprints_architect_approval_web.py - the approval page and its endpoint, and what startup does with runs.
import time

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("langgraph")

from blueprints.architect import runs  # noqa: E402
from tests.blueprint_fixtures import good, reply  # noqa: E402
from tests.test_blueprints_architect_checkpoints import Crash, Desk, starts  # noqa: E402
from tests.test_blueprints_architect_render import result as finished  # noqa: E402
from tests.test_blueprints_architect_web import H, client, waiting  # noqa: E402,F401  (fixture re-export)
from tests.webutil import make_settings  # noqa: E402
from web.app import create_app  # noqa: E402


def paused(c, **changes):
    draft = {"kind": "approval", "version": 1, "round": 1, "changes_left": 2, "draft": "d" * 16, "title": "Refunds <b>x</b>",
             "summary": "Answers and refunds.", "topology": "router", "monthly_usd": 1234.5, "budget_usd_month": 2000, "latency_s": 4.2,
             "latency_target_s": 5.0, "uncovered": [], "notice": "",
             "components": [{"id": "kb", "kind": "retrieval", "role": "policy articles", "uses": ""},
                            {"id": "answer", "kind": "model", "role": "writes", "uses": "claude-haiku-4-5"}], **changes}
    rid = runs.STORE.create_run(c.conn, {"phase": "design", "consent": True, "approval": True}, "new", "x", time.time())
    runs.STORE.finish(c.conn, rid, "waiting", draft, None, time.time())
    return rid


def decide(c, rid, headers=H, **body):
    return c.post(f"/api/architect/runs/{rid}/decision", json={"round": 1, "action": "approve", **body}, headers=headers)


def test_the_box_is_off_by_default_and_reaches_the_run(client):  # noqa: F811
    html = client.get("/architect").text
    assert 'id="arch-approval"' in html and "checked" not in html[html.index('id="arch-approval"'):][:40]
    for extra, stored in (({}, False), ({"approval": True}, True)):
        client.conn.execute("DELETE FROM architect_runs")
        rid = client.post("/api/architect/runs", json={"description": "x", "consent": True, **extra}, headers=H).json()["id"]
        assert runs.STORE.get_run(client.conn, rid)["input"]["approval"] is stored


def test_the_form_says_a_design_is_public_and_offers_to_keep_it_private(client):  # noqa: F811
    html = client.get("/architect").text
    assert "where everyone can read it" in html and "checked" not in html[html.index('id="arch-private"'):][:40]
    assert 'listed: !document.getElementById("arch-private").checked' in client.get("/static/blueprints-architect.js").text
    for extra, stored in (({}, False), ({"listed": True}, True)):                       # a page from before this change never makes a design public
        client.conn.execute("DELETE FROM architect_runs")
        rid = client.post("/api/architect/runs", json={"description": "x", "consent": True, **extra}, headers=H).json()["id"]
        assert runs.STORE.get_run(client.conn, rid)["input"]["listed"] is stored


def test_the_page_shows_the_draft_and_three_decisions(client):  # noqa: F811
    page = client.get(f"/architect/r/{paused(client)}").text
    for text in ("Refunds &lt;b&gt;x&lt;/b&gt;", "Answers and refunds.", "router", "$1,234.50", "budget $2,000", "4.2 s", "target 5.0 s",
                 "policy articles", "small model", 'data-action="approve"', 'data-action="stop"', 'id="arch-change-text"', "(2 left)"):
        assert text in page, text
    assert 'id="arch-answers"' not in page
    last = client.get(f"/architect/r/{paused(client, changes_left=0, round=3)}").text
    assert 'id="arch-change"' not in last and "used both changes" in last and 'data-action="approve"' in last


def test_a_decision_is_stored_for_exactly_this_draft_and_a_double_click_gets_409(client):  # noqa: F811
    rid = paused(client)
    assert decide(client, rid, action="change", text="  Log refunds. ").status_code == 200 and client.started == [rid]
    run = runs.STORE.get_run(client.conn, rid)
    assert run["status"] == "queued" and run["input"]["decision"] == {"round": 1, "draft": "d" * 16, "action": "change", "text": "Log refunds."}
    assert decide(client, rid).status_code == 409 and client.started == [rid]


def test_two_clicks_that_both_saw_the_waiting_run_have_one_winner(client, monkeypatch):  # noqa: F811
    rid = paused(client)
    seen = runs.STORE.get_run(client.conn, rid)
    monkeypatch.setattr(runs.STORE, "get_run", lambda conn, run_id: dict(seen))       # both read before either wrote
    assert [decide(client, rid).status_code, decide(client, rid, action="stop").status_code] == [200, 409]
    assert client.started == [rid]


def test_refused_decisions(client):  # noqa: F811
    rid = paused(client)
    assert decide(client, rid, headers={"origin": "https://evil.example"}).status_code == 403
    assert decide(client, rid, round=2).status_code == 409                             # another draft
    assert decide(client, rid, action="change", text="  ").status_code == 400
    assert decide(client, rid, action="change", text="x" * 301).status_code == 422
    assert decide(client, rid, action="publish").status_code == 422
    assert decide(client, "0" * 32).status_code == 404
    third = decide(client, paused(client, changes_left=0), action="change", text="more")
    assert third.status_code == 409 and "both changes" in third.json()["detail"]
    assert client.started == [] and runs.STORE.status_of(client.conn, rid) == "waiting"


def test_questions_and_approval_do_not_answer_for_each_other(client):  # noqa: F811
    rid = paused(client)
    assert client.post(f"/api/architect/runs/{rid}/answers", json={"answers": {}}, headers=H).status_code == 409
    questions, _ = waiting(client)
    assert decide(client, questions).status_code == 409 and client.started == []


def test_a_decision_after_thirty_minutes_is_refused_and_the_page_says_why(client):  # noqa: F811
    rid = paused(client)
    client.conn.execute("UPDATE architect_runs SET finished_at=? WHERE id=?", (time.time() - runs.WAIT_SECONDS - 5, rid))
    assert decide(client, rid).status_code == 409 and client.started == []
    assert "No answer came within 30 minutes" in client.get(f"/architect/r/{rid}").text


def test_the_approval_step_is_listed_only_when_the_visitor_asked_for_it(client):  # noqa: F811
    for approval in (True, False):
        rid = runs.STORE.create_run(client.conn, {"phase": "design", "approval": approval}, "new", "x", time.time())
        assert ("Your approval" in client.get(f"/architect/r/{rid}").text) is approval


def test_a_finished_example_is_offered_only_when_there_is_one(client):  # noqa: F811
    assert "See a finished example" not in client.get("/architect").text
    rid = runs.STORE.create_run(client.conn, {"phase": "design"}, "new", "x", time.time() - 30 * 86400, showcase=True)
    runs.STORE.finish(client.conn, rid, "passed", finished(), None, time.time())
    assert f'href="/architect/r/{rid}">See a finished example' in client.get("/architect").text
    assert client.get(f"/architect/r/{rid}").status_code == 200                        # kept although older than 7 days


# startup: the whole app, not only the store

def start_app(tmp_path, monkeypatch, model, enabled="1"):
    for key, value in (("ARCHITECT_ENABLED", enabled), ("OPENROUTER_API_KEY", "k"), ("ARCHITECT_FAST_MODELS", "m"), ("ARCHITECT_STRONG_MODELS", "m")):
        monkeypatch.setenv(key, value)
    from core.control import brake
    monkeypatch.setattr(brake, "_fetch", lambda *a: None)                              # never the network
    monkeypatch.setattr("core.agent.gateway.chat_factory", lambda cfg: lambda name: model)
    from web import blueprints_architect
    from tests.test_blueprints_architect_checkpoints import SOURCES
    monkeypatch.setattr(blueprints_architect, "sources", lambda app: SOURCES)
    return TestClient(create_app(make_settings(tmp_path, db_path=str(tmp_path / "a.db"))), base_url="http://blueprints.localhost")


def wait_until_over(desk):
    end = time.monotonic() + 30
    while runs.STORE.status_of(desk.conn, desk.id) in ("queued", "running") and time.monotonic() < end:
        time.sleep(0.05)
    return runs.STORE.status_of(desk.conn, desk.id)


def test_a_design_cut_off_by_a_restart_is_finished_by_the_next_start(tmp_path, monkeypatch):
    desk = Desk(tmp_path, approval=False)
    with pytest.raises(Crash):
        desk.work(crash_at=starts("check"))
    app = start_app(tmp_path, monkeypatch, desk.model)
    assert wait_until_over(desk) == "passed" and desk.kinds().count("draft") == 1
    page = app.get(f"/architect/r/{desk.id}").text
    assert "The run continued from its last finished step" in page and "Passed the review" in page
    assert desk.rows() == [0, 0]                                                        # opening the page cleaned the checkpoints


def test_a_paused_draft_can_be_approved_after_a_restart(tmp_path, monkeypatch):
    desk = Desk(tmp_path)
    desk.work()
    app = start_app(tmp_path, monkeypatch, desk.model)
    assert 'data-action="approve"' in app.get(f"/architect/r/{desk.id}").text
    assert decide(app, desk.id).status_code == 200
    assert wait_until_over(desk) == "passed" and desk.kinds() == ["musthaves", "draft", "record", "review"]


def test_with_the_agent_off_a_restart_ends_the_run_as_before(tmp_path, monkeypatch):
    desk = Desk(tmp_path, approval=False)
    with pytest.raises(Crash):
        desk.work(crash_at=starts("check"))
    app = start_app(tmp_path, monkeypatch, desk.model, enabled="0")
    assert runs.STORE.status_of(desk.conn, desk.id) == "interrupted"
    assert "The server restarted during this run, so it was stopped" in app.get(f"/architect/r/{desk.id}").text
