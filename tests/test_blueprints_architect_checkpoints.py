# tests/test_blueprints_architect_checkpoints.py - the design graph saves every step: runs continue after a crash and
# pause for the visitor's approval, and a decision or a paid step is never applied twice.
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("langgraph")

from blueprints.architect import checkpoints, graph, review, runs  # noqa: E402
from blueprints.cost import load_pricing  # noqa: E402
from core.agent.config import AgentConfig  # noqa: E402
from core.db import connect  # noqa: E402
from tests.blueprint_fixtures import CONTEXT, RoutedModel, good, reply  # noqa: E402
from tests.test_blueprints_architect_record import a_record  # noqa: E402

CFG = AgentConfig(enabled=True, fast_models=["m"], strong_models=["m"], prices={"m": (0.0, 0.0)}, run_usd=0.08, daily_usd=0.25,
                  run_tokens=10_000_000, run_tool_calls=1, run_seconds=60)
SOURCES = {"lint_context": CONTEXT, "pricing": load_pricing(), "index_rows": [], "entry_for": lambda i: None, "patterns": []}
PASS = {**{a: 4 for a in review.AREAS}, "findings": [], "attacks": [], "summary": "ready"}
INPUT = {"phase": "design", "consent": True, "title": "Refund support agent", "use_case": "customer support", "approval": True,
         "profile": {**good()["profile"], "latency": "near_real_time"}, "description": "SECRET VISITOR TEXT"}
WISH = "Log every refund with the approver."


class Crash(BaseException):
    """The process died here: nothing after this point ran."""


def changed(text="Every refund is logged with the approver."):
    return reply({"blueprint": {"summary": text}, "record": None})


class Desk:
    """One run in a database, worked the way the Runner does it; `crash_at(type, payload)` kills it at an event."""

    def __init__(self, tmp_path, **changes):
        self.conn = connect(str(tmp_path / "a.db"))
        runs.STORE.ensure_schema(self.conn)
        self.id = runs.STORE.create_run(self.conn, {**INPUT, **changes}, "new", "ip", time.time())
        self.model = RoutedModel({"musthaves": [reply({"musthaves": []})], "draft": [reply({"blueprint": good()})],
                                  "record": [reply(a_record())], "review": [reply(PASS)], "fix": [changed()]})

    def work(self, crash_at=lambda t, p: False):
        runs.STORE.set_running(self.conn, self.id)

        def emit(type, payload):
            if crash_at(type, payload):
                raise Crash
            runs.STORE.add_event(self.conn, self.id, type, payload, time.time())
        status, result = runs.make_work(lambda: CFG, lambda cfg: lambda name: self.model, lambda: SOURCES)(self.conn, self.id, emit)
        runs.STORE.finish(self.conn, self.id, status, result, None, time.time())
        return status, result

    def restart(self):
        ids = runs.recover(self.conn, CFG, time.time())
        return self.id in ids

    def decide(self, action, text="", **changes):
        paused = runs.STORE.get_run(self.conn, self.id)["result"]
        decision = {"round": paused["round"], "draft": paused["draft"], "action": action, "text": text, **changes}
        assert runs.STORE.requeue(self.conn, self.id, {**runs.STORE.get_run(self.conn, self.id)["input"], "decision": decision})

    def kinds(self):
        return [next(k for k, marker in RoutedModel.MARKERS.items() if marker in m[0].content) for m in self.model.calls]

    def log(self):
        return [e["payload"].get("text") for e in runs.STORE.events(self.conn, self.id) if e["type"] in ("info", "error", "resumed")]

    def rows(self):
        return [self.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("checkpoints", "writes")]


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def starts(name):
    return lambda t, p: t == "node" and p == {"name": name, "status": "start"}


# approval

def test_the_pause_shows_the_clean_draft_and_approve_runs_the_review_once(desk):
    status, paused = desk.work()
    assert status == "waiting" and paused["kind"] == "approval" and paused["round"] == 1 and paused["changes_left"] == 2
    assert paused["title"] == "Refund support agent" and paused["topology"] == "router" and paused["summary"]
    assert len(paused["components"]) == 5 and paused["monthly_usd"] > 0 and 0 < paused["latency_s"] <= paused["latency_target_s"]
    assert "review" not in desk.kinds()
    desk.decide("approve")
    status, result = desk.work()
    assert status == "passed" and result["blueprint"]["id"] == "refund-support-agent"
    assert desk.kinds() == ["musthaves", "draft", "record", "review"]


def test_a_change_goes_to_the_fix_step_as_one_problem_and_the_visitor_is_asked_again(desk):
    desk.work()
    desk.decide("change", WISH)
    status, paused = desk.work()
    assert status == "waiting" and paused["round"] == 2 and paused["changes_left"] == 1
    assert paused["summary"] == "Every refund is logged with the approver." and "reworked" in paused["notice"]
    sent = next(m[1].content for m in desk.model.calls if "You fix a design" in m[0].content)
    assert WISH in sent and sent.startswith("<untrusted_brief>")
    desk.decide("approve")
    assert desk.work()[0] == "passed"
    seen = next(m[1].content for m in desk.model.calls if "principal engineer reviewing" in m[0].content)
    assert WISH not in seen and "SECRET VISITOR TEXT" not in seen               # the reviewer never sees the visitor's words


def test_after_two_changes_none_are_left(desk):
    desk.model.routes["fix"] = [changed("One."), changed("Two.")]
    desk.work()
    for n in (1, 2):
        desk.decide("change", WISH)
        paused = desk.work()[1]
        assert paused["round"] == n + 1 and paused["changes_left"] == 2 - n


def test_stop_ends_not_ready_with_the_last_clean_draft_and_no_review(desk):
    desk.work()
    desk.decide("stop")
    status, result = desk.work()
    assert status == "not_ready" and "you stopped at the draft" in result["reason"] and result["blueprint"]["components"]
    assert result["review"] is None and "review" not in desk.kinds()


def test_a_change_that_fails_keeps_the_earlier_draft_and_says_so(desk):
    desk.model.routes["fix"] = [reply("no"), reply("still no")]
    before = desk.work()[1]
    desk.decide("change", WISH)
    status, paused = desk.work()
    assert status == "waiting" and paused["summary"] == before["summary"] and "could not be made" in paused["notice"]
    assert paused["changes_left"] == 1 and any("could not be made" in (t or "") for t in desk.log())


def test_a_change_that_alters_nothing_is_reported_as_such(desk):
    desk.model.routes["fix"] = [reply({"blueprint": {}, "record": None})]
    desk.work()
    desk.decide("change", WISH)
    assert "altered nothing" in desk.work()[1]["notice"]


def test_a_change_without_budget_left_finishes_the_run_with_the_draft(desk):
    desk.work()
    runs.STORE.add_usage(desk.conn, desk.id, 1.0, 1)
    desk.decide("change", WISH)
    status, result = desk.work()
    assert status == "not_ready" and "budget" in result["reason"] and result["blueprint"]["components"]


def test_without_the_box_a_run_never_pauses(tmp_path):
    desk = Desk(tmp_path, approval=False)
    assert desk.work()[0] == "passed" and desk.kinds() == ["musthaves", "draft", "record", "review"]


# resume: one test for each row of the table in the design (4.4)

def test_a_crash_after_the_record_continues_without_paying_for_the_draft_again(tmp_path):
    desk = Desk(tmp_path, approval=False)
    with pytest.raises(Crash):
        desk.work(crash_at=starts("check"))
    assert desk.kinds() == ["musthaves", "draft", "record"] and desk.restart()
    assert desk.work()[0] == "passed" and desk.kinds() == ["musthaves", "draft", "record", "review"]
    assert any("continues from its last finished step" in (t or "") for t in desk.log())


KILLED = """
import os, pathlib, sys
from tests.test_blueprints_architect_checkpoints import Desk, starts
desk = Desk(pathlib.Path(sys.argv[1]), approval=False)
print(desk.id, flush=True)
desk.work(crash_at=lambda t, p: starts("review")(t, p) and os._exit(9))
"""


def test_a_process_killed_without_any_goodbye_had_already_saved_its_steps(tmp_path):
    root = Path(__file__).resolve().parent.parent
    out = subprocess.run([sys.executable, "-c", KILLED, str(tmp_path)], cwd=root, capture_output=True, text=True,
                         env={**os.environ, "PYTHONPATH": str(root)})
    assert out.returncode == 9, out.stderr[-1500:]
    desk = Desk(tmp_path)
    desk.id = out.stdout.strip()
    assert desk.restart() and desk.work()[0] == "passed" and desk.kinds() == ["review"]


def test_a_crash_before_the_first_saved_step_starts_the_design_from_the_beginning(tmp_path):
    desk = Desk(tmp_path, approval=False)
    with pytest.raises(Crash):
        desk.work(crash_at=starts("musthaves"))
    assert desk.restart() and desk.work()[0] == "passed"


def test_a_crash_in_the_questions_phase_repeats_only_that_call(tmp_path):
    desk = Desk(tmp_path, phase="clarify")
    desk.model.routes["clarify"] = [reply({"title": "H", "use_case": "support", "profile": {}, "stated": []})] * 2
    with pytest.raises(Crash):
        desk.work(crash_at=lambda t, p: t == "questions")
    assert desk.restart() and desk.work()[0] == "waiting" and desk.kinds() == ["clarify", "clarify"]


def test_a_design_that_needed_no_questions_does_not_pay_for_clarify_again(tmp_path):
    desk = Desk(tmp_path, phase="clarify")
    p = INPUT["profile"]
    desk.model.routes["clarify"] = [reply({"title": "Refund support agent", "use_case": "customer support", "profile": p, "stated": list(p)})]
    assert desk.work()[1]["kind"] == "approval"
    desk.decide("approve")
    assert desk.work()[0] == "passed" and desk.kinds().count("clarify") == 1


def test_a_resumed_refine_does_not_pay_for_the_requirements_again(tmp_path):
    desk = Desk(tmp_path, approval=False, instruction="budget $300 a month", previous=good())
    from blueprints.architect import prompts
    asked = []
    real = desk.model.invoke

    def invoke(messages):
        if prompts.REPROFILE_SYSTEM in messages[0].content:
            asked.append(1)
            return reply({"profile": INPUT["profile"]})
        return real(messages)
    desk.model.invoke = invoke
    with pytest.raises(Crash):
        desk.work(crash_at=starts("record"))
    assert desk.restart() and desk.work()[0] == "passed" and asked == [1]


def test_a_crash_while_a_decision_is_applied_applies_it_once(desk):
    desk.work()
    desk.decide("change", WISH)
    with pytest.raises(Crash):                                  # after the pause returned, before the step was saved
        desk.work(crash_at=lambda t, p: p == {"name": "approve", "status": "end"})
    assert desk.restart()
    status, paused = desk.work()
    assert status == "waiting" and paused["round"] == 2 and desk.kinds().count("fix") == 1


def test_a_crash_after_a_change_goes_back_to_waiting_and_does_not_change_the_draft_twice(desk):
    desk.work()
    desk.decide("change", WISH)
    with pytest.raises(Crash):                                  # the graph paused for round 2, but the run was not marked waiting
        desk.work(crash_at=lambda t, p: str(p.get("text", "")).startswith("The draft passed"))
    assert runs.STORE.status_of(desk.conn, desk.id) == "running" and desk.restart()
    status, paused = desk.work()                                # the run's input still holds the decision for round 1
    assert status == "waiting" and paused["round"] == 2 and desk.kinds().count("fix") == 1


@pytest.mark.parametrize("stale", [{"round": 7}, {"draft": "0" * 16}])
def test_a_decision_for_another_draft_is_not_applied(desk, stale):
    first = desk.work()[1]
    desk.decide("approve", **stale)
    assert desk.work() == ("waiting", first) and "review" not in desk.kinds()


def test_a_run_that_crashed_after_its_last_step_uses_the_stored_result(tmp_path):
    desk = Desk(tmp_path, approval=False)
    runs.STORE.set_running(desk.conn, desk.id)
    work = runs.make_work(lambda: CFG, lambda cfg: lambda name: desk.model, lambda: SOURCES)
    first = work(desk.conn, desk.id, lambda *a: None)           # the graph ended; the process died before the run was marked finished
    calls = len(desk.model.calls)
    assert desk.restart() and desk.work() == first and len(desk.model.calls) == calls


def test_a_checkpoint_that_cannot_be_read_counts_as_missing(desk):
    desk.work()
    desk.conn.execute("UPDATE checkpoints SET checkpoint=x'c1ff00'")
    desk.decide("approve")
    desk.model.routes.update(musthaves=[reply({"musthaves": []})], draft=[reply({"blueprint": {**good(), "summary": "Another draft."}})],
                             record=[reply(a_record())])
    status, paused = desk.work()
    assert status == "waiting" and paused["summary"] == "Another draft."        # the old approval is not used for a draft never shown
    assert "review" not in desk.kinds()


def test_a_locked_database_is_a_failure_not_a_missing_checkpoint(desk):
    class Locked:
        def __getattr__(self, name):
            raise sqlite3.OperationalError("database is locked")

    class App:
        def get_state(self, config):
            raise sqlite3.OperationalError("database is locked")
    saved, checkpoints.build_graph = checkpoints.build_graph, lambda ctx, saver: App()
    try:
        with pytest.raises(sqlite3.OperationalError):
            checkpoints.resume(None, Locked(), "x:1", None)
    finally:
        checkpoints.build_graph = saved


# startup and cleaning up

def test_a_paused_run_survives_a_restart_and_a_new_graph_version_ends_it(desk, monkeypatch):
    desk.work()
    assert not desk.restart() and runs.STORE.status_of(desk.conn, desk.id) == "waiting"
    monkeypatch.setattr(runs, "GRAPH_VERSION", graph.GRAPH_VERSION + 1)
    assert not desk.restart()
    assert runs.STORE.status_of(desk.conn, desk.id) == "interrupted" and desk.log()[-1] == runs.UPDATED
    assert runs.STORE.runs_today(desk.conn, "ip", time.time()) == 0


def test_a_running_design_starts_over_when_the_graph_version_changed(tmp_path, monkeypatch):
    desk = Desk(tmp_path, approval=False)
    with pytest.raises(Crash):
        desk.work(crash_at=starts("check"))
    monkeypatch.setattr(checkpoints, "GRAPH_VERSION", graph.GRAPH_VERSION + 1)
    desk.model.routes.update(musthaves=[reply({"musthaves": []})], draft=[reply({"blueprint": good()})], record=[reply(a_record())])
    assert desk.restart() and desk.work()[0] == "passed" and desk.kinds().count("draft") == 2


def test_a_run_continues_at_most_twice(desk):
    for allowed in (True, True, False):
        runs.STORE.set_running(desk.conn, desk.id)
        assert desk.restart() is allowed
    assert runs.STORE.status_of(desk.conn, desk.id) == "interrupted"


def test_a_run_older_than_an_hour_does_not_continue(desk):
    desk.conn.execute("UPDATE architect_runs SET created_at=?", (time.time() - 3700,))
    assert not desk.restart() and runs.STORE.status_of(desk.conn, desk.id) == "interrupted"


@pytest.mark.parametrize("why", ["config", "switch", "stop_all"])
def test_nothing_continues_while_the_agent_is_off_or_stopped(desk, why, monkeypatch):
    cfg = CFG
    if why == "config":
        cfg = AgentConfig(enabled=False)
    elif why == "switch":
        runs.STORE.set_enabled(desk.conn, False)
    else:
        monkeypatch.setattr(runs.STORE, "control", lambda conn, c, now: (c, "Paused by the owner."))
    assert runs.recover(desk.conn, cfg, time.time()) == []
    assert runs.STORE.status_of(desk.conn, desk.id) == "interrupted"


def test_an_approval_nobody_answers_expires_and_its_checkpoint_goes(desk):
    desk.work()
    runs.housekeep(desk.conn, time.time() + 60)
    assert min(desk.rows()) > 0                                 # still waiting: kept
    runs.housekeep(desk.conn, time.time() + runs.WAIT_SECONDS + 5)
    assert runs.STORE.status_of(desk.conn, desk.id) == "expired" and desk.log()[-1].startswith("No answer came within 30 minutes")
    assert desk.rows() == [0, 0]


def test_a_finished_run_leaves_no_checkpoint_rows_and_other_runs_keep_theirs(tmp_path):
    desk = Desk(tmp_path, approval=False)
    desk.work()
    done, desk.id = desk.id, runs.STORE.create_run(desk.conn, INPUT, "new", "ip2", time.time())
    desk.model.routes.update(musthaves=[reply({"musthaves": []})], draft=[reply({"blueprint": good()})], record=[reply(a_record())])
    desk.work()
    runs.housekeep(desk.conn, time.time())
    left = {r["thread_id"] for r in desk.conn.execute("SELECT thread_id FROM checkpoints UNION SELECT thread_id FROM writes")}
    assert left == {checkpoints.thread_id(desk.id)} and done != desk.id


def test_everything_saved_is_plain_json(desk):
    desk.work()
    with checkpoints.open_saver(desk.conn) as saver:
        values = saver.get_tuple({"configurable": {"thread_id": checkpoints.thread_id(desk.id)}}).checkpoint["channel_values"]
    state = {k: v for k, v in values.items() if k in graph.State.__annotations__}
    assert state["body"] and json.loads(json.dumps(state)) == state


@pytest.mark.skipif(os.environ.get("LANGGRAPH_STRICT_MSGPACK") == "true", reason="this is the strict run")
def test_pause_and_resume_also_work_with_strict_checkpoint_types():
    """The container sets LANGGRAPH_STRICT_MSGPACK=true; it is read at import, so it needs its own process."""
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", __file__, "-k", "approve or crash"],
                         cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True,
                         env={**os.environ, "LANGGRAPH_STRICT_MSGPACK": "true"})
    assert out.returncode == 0, out.stdout[-1500:]
