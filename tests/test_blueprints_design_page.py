"""One page shape for every design: the ready ones, old runs of the AI agent, and odd designs a model may produce."""
import json
import shutil
import time
from pathlib import Path

import pytest

from blueprints import design_page, dossier, facts
from blueprints.architect.record import Record
from blueprints.cost import load_pricing
from blueprints.linter import lint
from tests.blueprint_fixtures import good
from tests.test_blueprints_architect_record import a_record

PRICING, NOW = load_pricing(), time.time()
LIB = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in Path("blueprints/library").glob("*.json")}
KINDS = {facts.CALC, facts.STATED, facts.ASSUMED, facts.JUDGED}


def titles(page):
    return [f["title"] for s in page["sections"] for f in s["folds"]]


def overlaps(d):
    boxes = [(n["col"], n["row"]) for n in d["nodes"]]
    return [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:] if a[0] == b[0] and abs(a[1] - b[1]) * design_page.ROW < design_page.H + 12]


@pytest.mark.parametrize("i", sorted(LIB))
def test_every_ready_design_has_its_texts_and_meets_its_own_targets(i):
    d = dossier.load(LIB[i])
    assert d and lint(LIB[i])["ok"] and set(d["run"]) <= {f["id"] for f in LIB[i]["failure_modes"]} and not overlaps(d)
    g = facts.groups(LIB[i], d, PRICING, NOW)
    assert len(g) == 13 and sum(len(x["rows"]) for x in g) == 87
    assert not [x["title"] for x in g if x["status"] and x["status"]["state"] == "missed"]
    assert all(r["value"] and r["kind"] in KINDS for x in g for r in x["rows"]), [r for x in g for r in x["rows"] if not r["value"]]
    page = design_page.page(LIB[i], d, PRICING, NOW)
    assert len(titles(page)) == 14 and len(page["four"]) == 4 and len(page["diagram"]["marks"]) >= 5
    assert max(m["n"] for m in page["diagram"]["marks"]) == len(page["steps"])


def test_a_text_about_another_version_or_with_a_wrong_name_is_left_out(tmp_path):
    body = LIB["docs-rag"]
    assert dossier.load({**body, "version": 99}) is None and dossier.load({**body, "id": "nope"}) is None
    shutil.copy("blueprints/dossier/docs-rag.json", tmp_path)
    assert dossier.load(body, tmp_path)
    for change in ({"run": {"no-such-failure": {"alert": "a", "action": "b"}}}, {"extra": 1}, {"edges": [["cust", "nobody", 1], ["cust", "api", 1]]}):
        (tmp_path / "docs-rag.json").write_text(json.dumps({**json.loads(Path("blueprints/dossier/docs-rag.json").read_text(encoding="utf-8")), **change}), encoding="utf-8")
        assert dossier.load(body, tmp_path) is None, change


def test_a_new_design_has_the_same_topics_as_a_ready_one():
    ready = design_page.page(LIB["support-agent"], dossier.load(LIB["support-agent"]), PRICING, NOW)
    notes = {k: "text" for k in ("goal", "users", "value", "wrong", "avoid", "state", "blast", "final", "rules", "degraded", "rerun", "drift", "effort", "team")}
    rec = Record.model_validate({**a_record(), "notes": notes, "decisions": [{"topic": "t", "chosen": "c", "instead": "i", "why": "w"}]}).model_dump()
    new = design_page.page(good(), dossier.from_rules(good(), rec), PRICING, NOW)
    assert titles(new) == titles(ready) and [s["title"] for s in new["sections"]] == [s["title"] for s in ready["sections"]]


def test_an_older_record_and_a_design_without_one_get_a_page_without_empty_topics():
    old = {k: v for k, v in Record.model_validate(a_record()).model_dump().items() if k not in ("notes", "decisions")}
    for rec in (old, None):
        page = design_page.page(good(), dossier.from_rules(good(), rec), PRICING, NOW)
        assert "Design patterns" in titles(page) and "Main decisions" not in titles(page) and "Load and cost" in titles(page)
        assert all(f["blocks"] for s in page["sections"] for f in s["folds"])
        assert not any(cell == "" for s in page["sections"] for f in s["folds"] for b in f["blocks"] if "table" in b for r in b["table"]["rows"] for cell in r[:2])


@pytest.mark.parametrize("models,gates,tools", [(1, 0, 0), (1, 1, 1), (2, 1, 2), (5, 2, 4), (9, 3, 8)])
@pytest.mark.parametrize("topology", ["workflow", "router", "orchestrator-workers", "supervisor", "evaluator-optimizer", "autonomous"])
def test_a_diagram_of_any_shape_has_no_overlap_and_no_loose_end(models, gates, tools, topology):
    b = good()
    b["topology"] = topology
    blank = {"capabilities": [], "mitigations": []}
    b["components"] = ([{"id": f"m{k}", "kind": "model", "name": f"A model with quite a long name {k}", "role": "r" * 160, "model": "claude-haiku-5-5", **blank} for k in range(models)]
                       + [{"id": f"g{k}", "kind": "human_gate", "name": f"Gate {k}", "role": "approves", **blank} for k in range(gates)]
                       + [{"id": f"t{k}", "kind": "tool", "name": f"Tool {k}", "role": "r", "capabilities": ["read", "write"] if k % 2 else ["read"], "mitigations": []} for k in range(tools)])
    b["flow"] = [{"id": f"s{k}", "component": f"m{k}", "input_tokens": 10, "output_tokens": 10, "calls": 1} for k in range(models)]
    b["guardrails"], b["threats"], b["eval_plan"], b["observability"] = [], [], [], []
    d = dossier.from_rules(b)
    ids = {n["id"] for n in d["nodes"]}
    assert not overlaps(d) and len(ids) == len(d["nodes"]) and all(x in ids and y in ids for x, y, _ in d["edges"])
    assert {n for _, _, n in d["edges"] if n} == set(range(1, len(d["steps"]) + 1)) and all(len(n["name"]) <= 24 and len(n["note"]) <= 28 for n in d["nodes"])
    b["failure_modes"] = []
    assert design_page.page(b, d, PRICING, NOW)["sections"]


def test_an_unpriced_model_or_a_budget_of_zero_shows_no_invented_number():
    b = good()
    b["components"][1]["model"] = "someone-elses-model"
    page = design_page.page(b, dossier.from_rules(b), PRICING, NOW)
    assert page["four"][0]["value"] == "not known" and page["four"][0]["status"] is None
    b = {**good(), "profile": {**good()["profile"], "budget_usd_month": 0}}
    assert design_page.page(b, dossier.from_rules(b), PRICING, NOW)["four"][0]["note"] == "a month"


def test_the_notes_of_a_model_never_cost_the_record():
    rec = Record.model_validate({**a_record(), "notes": {"goal": 7, "users": "x" * 900, "surprise": []}, "decisions": ["no", {"topic": "t"}]})
    assert rec.notes.goal == "" and len(rec.notes.users) == 200 and rec.decisions[0].topic == "t" and len(rec.decisions) == 1
    assert Record.model_validate({**a_record(), "notes": None, "decisions": None}).decisions == []


def test_a_long_prompt_costs_what_the_price_list_says():
    from blueprints.cost import estimate
    b = good()
    b["components"][1]["model"] = "claude-haiku-5-5"
    b["flow"][1].update(input_tokens=200_000, output_tokens=1000)
    assert estimate(b, PRICING, NOW)["steps"][1]["usd"] == pytest.approx(.2 * .5 + .001 * 2.5)
