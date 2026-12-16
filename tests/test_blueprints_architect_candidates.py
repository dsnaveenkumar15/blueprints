# tests/test_blueprints_architect_candidates.py
import pytest

pytest.importorskip("langchain_core")

from blueprints.architect import candidates  # noqa: E402
from blueprints.cost import load_pricing  # noqa: E402
from blueprints.decision import decide  # noqa: E402
from tests.blueprint_fixtures import CONTEXT, good, reply, scripted_gateway  # noqa: E402

NOW = 1_790_877_600.0


def test_slugs_are_valid_blueprint_ids():
    assert candidates.slug("Refund helper for the EU shop!") == "refund-helper-for-the-eu-shop"
    assert candidates.slug("42 bots") == "d-42-bots" and candidates.slug("!!!") == "design"


def test_a_draft_cannot_change_its_id_profile_or_topology():
    sneaky = {**good(), "id": "other-id", "topology": "autonomous",
              "profile": {**good()["profile"], "risk": "low", "autonomy": "act_autonomously"}}
    gw = scripted_gateway({"free": [reply({"blueprint": sneaky})]})
    b = candidates.brief("Refund support agent", "customer support", good()["profile"])
    body = candidates.draft(gw, "router", b, decide(b["profile"]), {"limits": {}, "references": [], "patterns": []})
    assert body["id"] == "refund-support-agent" and body["topology"] == "router" and body["profile"] == good()["profile"]


def test_topology_differs_is_not_counted_as_a_warning():
    alt = good()
    alt["topology"] = "workflow"
    s = candidates.score(alt, CONTEXT, load_pricing(), NOW)
    assert s["warnings"] == 0 and s["topology"] == "workflow"


def test_the_visitors_own_words_reach_the_draft_as_requirements_text():
    seen = []
    gw = scripted_gateway({"free": [reply({"blueprint": good()})]})
    real = gw.invoke
    gw.invoke = lambda messages, role=None: (seen.append(messages[1].content), real(messages, role=role))[1]
    b = candidates.brief("Refund support agent", "customer support", good()["profile"])
    candidates.draft(gw, "router", b, decide(b["profile"]), {"limits": {}, "references": [], "patterns": []},
                     requirements="It may not approve anything above Rs 2 lakh.")
    assert "requirements_text" in seen[0] and "Rs 2 lakh" in seen[0]
