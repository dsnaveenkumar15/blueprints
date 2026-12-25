"""The architect always ends with a usable design (spec 2026-12-25 section 14), and never with a false pass."""
import json
import time

import pytest

pytest.importorskip("langgraph")

from blueprints.architect import budget, candidates, clarify, fallback, render, review, runs  # noqa: E402
from blueprints.architect.graph import Context, run_design  # noqa: E402
from blueprints.cost import estimate, load_pricing  # noqa: E402
from blueprints.decision import decide  # noqa: E402
from core.agent.config import AgentConfig  # noqa: E402
from tests.blueprint_fixtures import CONTEXT, good, reply, routed_gateway  # noqa: E402
from tests.test_blueprints_architect_record import a_record  # noqa: E402

PRICING, NOW = load_pricing(), time.time()
OK = {**{a: 4 for a in review.AREAS}, "findings": [], "attacks": [], "summary": "ready"}
PROFILE = {**good()["profile"], "latency": "near_real_time"}


def with_profile(**over):
    return candidates.brief("Claims helper", "claims", {**PROFILE, **over})


def fail(**over):
    return reply({**OK, "security": 3, "summary": "no", "findings": [{"area": "security", "blocking": True, "problem": "p", "fix": "f"}], **over})


def run(routes, brief=None, rows=(), entry=None, **inputs):
    events, gw = [], routed_gateway(routes)
    ctx = Context(gateway=gw, emit=lambda t, p: events.append((t, p)), lint_context=CONTEXT, pricing=PRICING,
                  index_rows=list(rows), entry_for=lambda _id: entry)
    out = run_design(ctx, {"brief": brief or with_profile(), "assumptions": [], "previous": None, "instruction": None, **inputs})
    return out, events, gw


def routes(**changes):
    return {"draft": [reply({"blueprint": good()})], "record": [reply(a_record())], "review": [reply(OK)], **changes}


def sent(gw, marker):
    text = next(m for m in gw.model.calls if marker in m[0].content)[1].content
    return json.loads(text.split("\n", 1)[1].rsplit("\n", 1)[0])


ROWS = [{"id": "refund-support", "title": "Refund support agent", "summary": "s", "topology": "router", "risk": "high", "profile": good()["profile"]}]


# --- cost against the budget -------------------------------------------------------------------------------------------
def test_the_draft_is_told_its_highest_cost_per_request_and_the_model_prices():
    _, _, gw = run(routes(), with_profile(volume_per_day=4000, budget_usd_month=3000))
    limits = sent(gw, "reference architectures")["constraints"]
    assert limits["max_usd_per_request"] == 0.025 and limits["model_prices"]["claude-haiku-4-5"] == {"input_per_mtok": 1.0, "output_per_mtok": 5.0}


def test_a_design_over_budget_goes_to_the_fix_step_before_any_review():
    cheap = good()
    cheap["components"][1]["model"] = "claude-haiku-4-5"
    result, _, gw = run(routes(fix=[reply({"blueprint": {"components": cheap["components"]}, "record": None})]), with_profile(budget_usd_month=1000))
    kinds = [next(k for k, mark in gw.model.MARKERS.items() if mark in m[0].content) for m in gw.model.calls]
    assert kinds == ["draft", "record", "fix", "review"] and result["verdict"] == "passed" and result["budget_gap"] is None
    problem = sent(gw, "You fix a design")["problems"][0]["problem"]
    assert "cost-over-budget" in problem and "$1,478" in problem and "$1,000" in problem and "answer" in problem


def test_when_the_fix_step_cannot_lower_the_cost_code_picks_cheaper_models_and_says_so():
    nothing = reply({"blueprint": {}, "record": None})
    result, events, _ = run(routes(fix=[nothing, nothing]), with_profile(budget_usd_month=1000))
    assert result["verdict"] == "passed" and result["cost"]["monthly_usd"] <= 1000
    assert {c["model"] for c in result["blueprint"]["components"] if c["kind"] == "model"} == {"claude-haiku-4-5"}
    assert any("Answerer" in t and "budget" in t for t in result["record"]["trade_offs"])
    assert any(t == "info" and "cheaper" in p["text"] for t, p in events)


def test_a_budget_too_small_for_any_model_gives_a_complete_design_with_the_gap_as_an_open_point():
    nothing = reply({"blueprint": {}, "record": None})
    result, _, gw = run(routes(fix=[nothing, nothing]), with_profile(budget_usd_month=50))
    assert result["verdict"] == "not_ready" and result["blueprint"]["components"] and result["record"] and result["review"]["passed"]
    assert result["budget_gap"]["budget_usd_month"] == 50 and "review" in result["reason"].lower()
    assert sent(gw, "principal engineer reviewing")["budget_gap"]["budget_usd_month"] == 50
    points = render.open_points(result)
    assert len(points) == 1 and "$50" in points[0]["text"] and render.badge(result) == "Complete design, 1 open point"


def test_the_cheaper_models_never_include_a_self_hosted_or_dearer_one_and_the_input_is_not_changed():
    body = {**good(), "profile": {**PROFILE, "budget_usd_month": 1000}}
    before = json.dumps(body)
    fitted, notes = budget.fit(body, PRICING, NOW)
    assert json.dumps(body) == before and len(notes) == 1 and not estimate(fitted, PRICING, NOW)["over_budget"]
    assert not any("ollama" in str(c.get("model")) for c in fitted["components"])
    assert budget.fit({**body, "profile": {**PROFILE, "budget_usd_month": 5}}, PRICING, NOW) is None
    assert budget.gap({**body, "profile": {**PROFILE, "budget_usd_month": 0}}, PRICING, NOW) is None


# --- a review that does not pass ----------------------------------------------------------------------------------------
def test_without_a_pass_the_best_reviewed_version_is_shown_not_the_last_one():
    better = fail(cost_and_scale=5, topology=5)
    worse = fail(security=2, evaluation=2)
    change = lambda n: reply({"blueprint": {"deployment": {"runtime": f"runtime {n}", "notes": ""}}, "record": None})  # noqa: E731
    result, _, _ = run(routes(review=[worse, better, worse], fix=[change("two"), change("three")]))
    assert result["verdict"] == "not_ready" and "three rounds" in result["reason"]
    assert result["blueprint"]["deployment"]["runtime"] == "runtime two" and result["review"]["scores"]["topology"] == 5
    assert render.badge(result) == "Complete design, 1 open point" and render.open_points(result)[0] == {"text": "P", "fix": "f"}


def test_a_review_that_fails_twice_leaves_a_complete_design_marked_not_reviewed():
    result, _, _ = run(routes(review=[RuntimeError("down")] * 2))
    assert result["verdict"] == "not_ready" and result["blueprint"]["components"] and result["record"] and result["review"] is None
    assert render.badge(result) == "Not reviewed" and "review" in render.open_points(result)[0]["text"]


# --- steps that fail ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("step", ["draft", "record", "review"])
def test_a_step_that_fails_once_is_tried_again_and_the_design_still_passes(step):
    result, events, _ = run(routes(**{step: [RuntimeError("down"), *routes()[step]]}))
    assert result["verdict"] == "passed" and any(t == "info" and "once more" in p["text"] for t, p in events)


def test_when_drafting_fails_for_good_the_nearest_ready_design_becomes_a_starting_point():
    brief = with_profile(data_sensitivity="regulated", volume_per_day=20000)
    result, _, _ = run({"draft": [RuntimeError("down")] * 2}, brief, rows=ROWS, entry={"body": good()})
    b = result["blueprint"]
    assert result["verdict"] == "not_ready" and result["fallback"] == "Refund support agent" and b["title"] == "Claims helper"
    assert b["profile"]["volume_per_day"] == 20000 and result["capacity"]["scales"] and result["diagram"]
    have = {g["kind"] for g in b["guardrails"]} | {c["kind"] for c in b["components"]}
    assert {m["kind"] for m in decide(brief["profile"])["mandatory"]} <= have
    assert render.badge(result) == "Starting point from fixed rules" and "fixed rules" in result["reason"]


def test_a_change_that_cannot_be_drafted_keeps_the_earlier_design():
    result, _, _ = run({"draft": [RuntimeError("down")] * 2}, previous=good(), instruction="cheaper", rows=ROWS, entry={"body": good()})
    assert result["blueprint"]["components"] == good()["components"] and "earlier design" in result["reason"]


def test_a_reference_the_rules_do_not_allow_still_gives_a_starting_point_on_an_allowed_topology():
    profile = {**PROFILE, "task_kinds": 1}
    ref = {**good(), "topology": "supervisor"}
    body = fallback.starting_point(ref, candidates.brief("X", "u", profile), decide(profile))
    assert body["topology"] in decide(profile)["allowed_topologies"] and "Refund support agent" in body["summary"]
    assert fallback.starting_point(None, candidates.brief("X", "u", profile), decide(profile)) is None


# --- before the design ------------------------------------------------------------------------------------------------
def test_a_description_the_model_cannot_read_becomes_questions():
    c = clarify.unread()
    assert c["known"] == [] and 1 <= len(c["questions"]) <= 4 and c["title"] and c["use_case"]
    profile, assumptions = clarify.apply_answers(c["profile"], c["known"], c["questions"], {})
    assert profile["latency"] and assumptions


def test_the_drafting_model_has_the_review_model_as_backup_but_never_reviews_its_own_design():
    cfg = AgentConfig(fast_models=["fast"], strong_models=["strong"], public_models=["free"])
    assert runs.roles(cfg, False) == {"bulk": ["fast", "strong"], "review": ["strong"]}
    assert runs.roles(cfg, True)["bulk"] == ["free", "fast", "strong"]


def test_an_older_result_without_the_new_fields_still_gets_a_label_and_points():
    old = {"verdict": "not_ready", "reason": "r", "blueprint": good(), "review": {"scores": {"security": 3}, "findings": [], "summary": "s"}}
    assert render.badge(old) == "Complete design, 1 open point" and render.open_points(old)[0]["text"].startswith("Security")
    assert render.badge({"verdict": "passed", "blueprint": good(), "review": {"scores": {"security": 4}, "findings": []}}) == "Passed the review"
