"""How the console explains the architect's runs."""
import time

import pytest

pytest.importorskip("langgraph")

from blueprints.architect import owner, runs  # noqa: E402
from core.agent import recorder  # noqa: E402
from core.agent.runs import Runner  # noqa: E402
from core.control import prompts  # noqa: E402
from core.control import runs as control_runs  # noqa: E402
from core.db import connect  # noqa: E402
from tests.agent_fakes import scripted_factory  # noqa: E402
from tests.blueprint_fixtures import reply  # noqa: E402
from tests.test_blueprints_architect_render import result as finished  # noqa: E402
from tests.test_blueprints_architect_runs import CFG, SOURCES  # noqa: E402

ITEM = {"prefix": "architect", "label": "Architect", "store": runs.STORE, "config_attr": "architect_config", "view": owner,
        "runner_attr": "architect_runner", "factory_attr": "architect_factory", "roles": {}}
MINE = "You read one request for an AI agent. Fill the profile from what is said and leave out what is not said. Never guess."


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "a.db"))
    runs.STORE.ensure_schema(c)
    control_runs.ensure(c)
    yield c
    c.close()


def test_the_owners_prompt_reaches_the_model_and_the_step_is_named(conn, tmp_path):
    from tests.agent_fakes import ScriptedModel
    prompts.register(owner.PROMPTS)
    version = prompts.save(conn, "architect.clarify", MINE, "", 1.0)
    prompts.record_try(conn, "architect.clarify", version, {"ok": True})
    prompts.make_live(conn, "architect.clarify", version, "", 1.0)
    model = ScriptedModel([reply({"title": "Helper", "use_case": "support", "profile": {}, "stated": []})])
    rid = runs.STORE.create_run(conn, {"phase": "clarify", "description": "An agent", "consent": True}, "new", "ip", time.time())
    work = runs.make_work(lambda: CFG, lambda cfg: lambda name: model, lambda: SOURCES)
    Runner(str(tmp_path / "a.db"), CFG, runs.STORE, work, runs.error_text)._run(rid)
    assert runs.STORE.status_of(conn, rid) == "waiting"
    sent = model.calls[0][0].content
    assert sent.startswith(prompts.entry("architect.clarify").compose(MINE)) and owner.p.UNTRUSTED.strip() in sent
    run = control_runs.detail(conn, ITEM, control_runs.ref_of(rid))
    call = run["calls_list"][0]
    assert [(s["title"], s["calls"]) for s in run["steps"]] == [("Understand the request", 1)]
    assert (call["step"], call["prompt_title"], call["version"]) == ("Understand the request", "Understand the request", version)


def test_ready_designs_are_shown_with_their_distance(conn, tmp_path):
    from blueprints.architect.clarify import DEFAULTS
    row = lambda i, **kw: {"id": i, "title": i.upper(), "topology": "single-agent", "summary": f"about {i}", "profile": {**DEFAULTS, **kw}}  # noqa: E731
    rid = runs.STORE.create_run(conn, {"description": "An agent"}, "new", "ip", time.time())
    with recorder.run(str(tmp_path / "a.db"), "architect", rid), recorder.step("ground"):
        owner.record_ground(dict(DEFAULTS), [row("same"), row("far", autonomy="act_autonomously", risk="high")], [{"id": "p1"}, {"id": "p2"}],
                            {"references": [{"id": "same"}], "patterns": [{"id": "p1", "name": "Retry", "when_to_use": "calls fail"}]})
    designs, patterns = control_runs.detail(conn, ITEM, control_runs.ref_of(rid))["lookups"]
    assert (designs["kept"], designs["total"]) == (1, 2) and designs["docs"][0]["title"] == "SAME" and designs["docs"][0]["kept"]
    assert designs["docs"][0]["distance"] < designs["docs"][1]["distance"] and not designs["docs"][1]["kept"]
    assert (patterns["kept"], patterns["total"]) == (1, 2) and patterns["docs"][0]["distance"] is None
    owner.record_ground(dict(DEFAULTS), [], [], {"references": [], "patterns": []})       # outside a run: nothing, no error


def test_a_finished_design_has_figures_to_compare_and_a_repeat_is_never_public():
    run = {"input": {"description": "d", "listed": True, "approval": True, "decision": {"x": 1}}, "result": finished()}
    figures = dict(owner.metrics(run))
    assert figures["Shape"] and "of 5" in figures["Lowest review score"] and figures["Design costs a month"].startswith("$")
    assert owner.again(run["input"]) == {"description": "d", "listed": False, "approval": False}
    assert owner.metrics({"input": {}, "result": None}) == [] and owner.title({"input": {}, "result": None}) == "Design request"


def test_every_prompt_text_is_the_start_of_a_message_and_stays_distinct():
    prompts.register(owner.PROMPTS)
    for e in owner.PROMPTS:
        assert prompts.find(e.text + " Reply with JSON").id == e.id and e.editable and e.locked.strip()
