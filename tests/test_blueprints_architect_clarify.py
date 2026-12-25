# tests/test_blueprints_architect_clarify.py
import pytest

pytest.importorskip("langchain_core")

from blueprints import samples  # noqa: E402
from blueprints.architect import clarify  # noqa: E402
from blueprints.decision import decide  # noqa: E402
from tests.blueprint_fixtures import reply, scripted_gateway  # noqa: E402

ALL = list(clarify.DEFAULTS)


def test_stated_valid_values_are_kept_and_invalid_or_unstated_ones_fall_back():
    profile, known = clarify.merge({"risk": "high", "latency": "warp-speed", "volume_per_day": 50},
                                   ["risk", "latency"])
    assert profile["risk"] == "high" and profile["latency"] == clarify.DEFAULTS["latency"]
    assert profile["volume_per_day"] == clarify.DEFAULTS["volume_per_day"] and known == ["risk"]


def test_nothing_is_asked_when_everything_is_known():
    assert clarify.questions(dict(clarify.DEFAULTS), ALL) == []


def test_a_field_that_changes_nothing_is_assumed_not_asked():
    known = [f for f in ALL if f != "parallelizable"]
    assert clarify.questions(dict(clarify.DEFAULTS), known) == []


def test_risk_is_asked_when_a_write_capability_is_still_possible():
    known = [f for f in ALL if f not in ("risk", "capabilities")]
    fields = [q["field"] for q in clarify.questions(dict(clarify.DEFAULTS), known)]
    assert set(fields) == {"risk", "capabilities"}


def test_budget_and_volume_are_asked_because_they_price_the_design():
    known = [f for f in ALL if f != "budget_usd_month"]
    assert [q["field"] for q in clarify.questions(dict(clarify.DEFAULTS), known)] == ["budget_usd_month"]


def test_at_most_four_questions_with_the_assumed_value_suggested():
    qs = clarify.questions(dict(clarify.DEFAULTS), [])
    assert 1 <= len(qs) <= 4
    for q in qs:
        assert clarify.OPTIONS[q["field"]][q["suggested"]][0] == clarify.DEFAULTS[q["field"]]


def test_answers_apply_and_skipped_fields_become_assumptions():
    asked = clarify.questions(dict(clarify.DEFAULTS), [])
    first = asked[0]["field"]
    profile, assumptions = clarify.apply_answers(dict(clarify.DEFAULTS), [], asked, {first: len(clarify.OPTIONS[first]) - 1})
    assert profile[first] == clarify.OPTIONS[first][-1][0]
    assert not any(a.startswith(clarify.TEXT[first].rstrip("?")) for a in assumptions) and len(assumptions) == len(ALL) - 1


@pytest.mark.parametrize("answers", [{"not_a_field": 0}, {"risk": 99}, {"risk": "0"}])
def test_answers_outside_the_offered_options_are_refused(answers):
    asked = [{"field": "risk"}]
    with pytest.raises(ValueError):
        clarify.apply_answers(dict(clarify.DEFAULTS), [], asked, answers)


def test_clarify_reads_the_description_through_the_model():
    gw = scripted_gateway({"free": [reply({"title": "Refund helper", "use_case": "customer support",
                                           "profile": {"capabilities": ["read", "write"], "risk": "high"},
                                           "stated": ["capabilities", "risk"]})]})
    out = clarify.clarify(gw, "An agent that refunds orders.")
    assert out["profile"]["capabilities"] == ["read", "write"] and out["known"] == ["risk", "capabilities"]
    assert all(q["field"] not in ("risk", "capabilities") for q in out["questions"])


def test_the_understanding_step_is_told_to_infer_volume_and_latency_from_cadence_words():
    from blueprints.architect import prompts
    text = prompts.CLARIFY_SYSTEM
    assert "every night" in text and "volume_per_day" in text and "batch" in text and "never list a field you guessed" in text


def test_the_understanding_step_reads_the_fields_that_give_a_design_its_shape():
    from blueprints.architect import prompts
    for field in ("task_kinds is 3", "knowledge is true", "quality_critical is true", "open_ended is true", "parallelizable is true",
                  "near_real_time when"):
        assert field in prompts.CLARIFY_SYSTEM


@pytest.mark.parametrize("sample", samples.SAMPLES, ids=lambda s: s["label"])
def test_a_sample_read_as_written_leads_to_its_own_topology_with_the_other_fields_assumed(sample):
    shape = ("latency", "autonomy", "capabilities", "open_ended", "task_kinds", "parallelizable", "knowledge", "quality_critical")
    profile, _ = clarify.merge({f: sample["profile"][f] for f in shape}, list(shape))
    assert decide(profile)["topology"] == sample["topology"]


def test_a_nightly_job_stated_by_the_model_is_taken_as_one_request_a_day_and_not_asked_again():
    gw = scripted_gateway({"free": [reply({"title": "Nightly digest", "use_case": "research", "profile": {"volume_per_day": 1, "latency": "batch"},
                                           "stated": ["volume_per_day", "latency"]})]})
    out = clarify.clarify(gw, "Every night, reads new papers and writes a digest.")
    assert out["profile"]["volume_per_day"] == 1 and out["profile"]["latency"] == "batch"
    assert all(q["field"] not in ("volume_per_day", "latency") for q in out["questions"])


def test_a_stated_volume_and_budget_keep_their_own_numbers_not_the_nearest_option():
    profile, known = clarify.merge({"volume_per_day": 4000, "budget_usd_month": 3000}, ["volume_per_day", "budget_usd_month"])
    assert profile["volume_per_day"] == 4000 and profile["budget_usd_month"] == 3000
    assert known == ["volume_per_day", "budget_usd_month"]


def test_the_model_may_give_volume_and_budget_as_any_number_not_only_the_listed_values():
    import json
    seen = []
    gw = scripted_gateway({"free": [reply({"title": "T", "use_case": "u", "profile": {"volume_per_day": 4000}, "stated": ["volume_per_day"]})]})
    real = gw.invoke
    gw.invoke = lambda messages, role=None: (seen.append(messages), real(messages, role=role))[1]
    out = clarify.clarify(gw, "About 4,000 requests a day.")
    fields = json.loads(seen[0][1].content.split("<untrusted_brief>")[1].split("</untrusted_brief>")[0])["profile_fields"]
    assert out["profile"]["volume_per_day"] == 4000
    assert isinstance(fields["volume_per_day"], str) and isinstance(fields["budget_usd_month"], str)
    assert "whole number" in fields["volume_per_day"] and "whole number" in fields["budget_usd_month"]
    assert fields["risk"] == ["low", "medium", "high"]
    from blueprints.architect import prompts
    text = prompts.CLARIFY_SYSTEM.lower()
    assert "exactly as written" in text and "never round" in text and "average" in text
