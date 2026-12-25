"""The instant answer: right for any requirements, not only for the samples."""
import itertools
import json
import time
from pathlib import Path

import pytest

from blueprints import advice, samples
from blueprints.cost import load_pricing
from blueprints.decision import decide
from blueprints.models import Profile

LIB = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in Path("blueprints/library").glob("*.json")}
ROWS = [{"id": i, "title": b["title"], "topology": b["topology"], "profile": b["profile"]} for i, b in LIB.items()]
PRICING, NOW = load_pricing(), time.time()
BASE = samples.SAMPLES[0]["profile"]


def answer(**over):
    p = Profile.model_validate({**BASE, **over}).model_dump()
    return advice.brief(p, ROWS, lambda i: {"body": LIB[i]}, PRICING, NOW)


def test_every_combination_of_the_form_gives_a_full_answer_that_agrees_with_the_rules():
    caps = [[], ["read"], ["read", "write"], ["read", "write", "payment"], ["read", "network"], ["read", "exec"]]
    n = 0
    for lat, risk, data, auto, cap, flags in itertools.product(("interactive", "near_real_time", "batch"), ("low", "medium", "high"),
            ("public", "internal", "pii", "regulated"), ("suggest", "act_with_approval", "act_autonomously"), caps, range(8)):
        p = {**BASE, "latency": lat, "risk": risk, "data_sensitivity": data, "autonomy": auto, "capabilities": cap,
             "open_ended": bool(flags & 1), "parallelizable": bool(flags & 1), "knowledge": bool(flags & 2), "quality_critical": bool(flags & 4)}
        d, t = decide(p), decide(p)["topology"]
        chosen = {name: on for name, on, _ in advice.patterns(p, t)}
        assert len(chosen) == 12 and len(advice.data_plan(p)) == len(advice.technology(p)) == 9
        assert chosen["Human approval"] == any(m["kind"] == "human_gate" for m in d["mandatory"])
        assert chosen["Queue"] == (lat != "interactive") and chosen["Outbox"] == ("payment" in cap)
        assert advice.risks(p, t) and len(advice.questions(p)) >= 2 and all(why for _, _, why in advice.patterns(p, t))
        assert all(name != advice.TOPOLOGY[t][0] and why for name, why in advice.rejected(d))
        n += 1
    assert n == 5184


@pytest.mark.parametrize("over", [{"volume_per_day": 1}, {"volume_per_day": 100_000_000}, {"budget_usd_month": 0}, {"budget_usd_month": 1},
                                  {"budget_usd_month": 10_000_000, "volume_per_day": 1}])
def test_extreme_numbers_give_a_clear_answer(over):
    a = answer(**over)
    assert len(a["load"]) == 3 and a["load"][2]["volume"] == a["volume"] * 100 and len(a["fit"]) == 3
    if over.get("budget_usd_month") == 0:
        assert a["max_per_request"] is None and "What may it cost per month?" in a["questions"] and all(f["fits"] for f in a["fit"])


def test_the_numbers_are_plain_arithmetic():
    a = answer(volume_per_day=2000, budget_usd_month=1500)
    assert a["max_per_request"] == 0.025 and a["load"][1]["max_per_request"] == pytest.approx(0.0025)
    assert a["peak"] == "250 an hour"
    assert [f["fits"] for f in a["fit"]] == [f["monthly"] <= 1500 for f in a["fit"]]
    assert a["fit"][0]["monthly"] < a["fit"][1]["monthly"] < a["fit"][2]["monthly"]


def test_without_published_designs_the_answer_still_works():
    a = advice.brief(Profile.model_validate(BASE).model_dump(), [], lambda i: None, PRICING, NOW)
    assert a["name"] and a["patterns"] and a["fit"] == [] and a["nearest"] == []


@pytest.mark.parametrize("value,text", [(None, "not known"), (0, "$0"), (4635, "$4,635"), (12.5, "$12.50"), (.025, "$0.025"), (.0067, "$0.0067"),
                                        (.0000001, "under $0.0001")])
def test_money_is_written_for_people(value, text):
    assert advice.usd(value) == text
