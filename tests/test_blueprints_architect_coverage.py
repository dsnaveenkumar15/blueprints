# tests/test_blueprints_architect_coverage.py
import pytest

pytest.importorskip("langchain_core")

from blueprints.architect import coverage, prompts  # noqa: E402
from blueprints.architect.llm import StepFailed  # noqa: E402
from tests.blueprint_fixtures import good, reply, scripted_gateway  # noqa: E402

LAKH = {"text": "It may not approve anything above Rs 2 lakh.", "any_of": ["2 lakh", "200000", "rs 2"]}
INDIA = {"text": "Data must stay in India.", "any_of": ["india", "indian region"]}


def test_a_stated_limit_written_another_way_still_counts_as_shown():
    design = good()
    design["summary"] = "Approvals above ₹2,00,000 go to a medical officer."
    assert coverage.missing([{"text": "t", "any_of": ["200000"]}], design, None) == []


def test_a_must_have_the_design_never_mentions_is_reported_with_the_visitors_words():
    design = good()
    design["summary"] = "Approvals above Rs 2 lakh go to a medical officer."
    gaps = coverage.missing([LAKH, INDIA], design, None)
    assert [g["text"] for g in gaps] == [INDIA["text"]]


def test_the_decision_record_counts_as_part_of_the_design():
    assert coverage.missing([INDIA], good(), {"context": "All data stays in India.", "targets": {"quality": "q"}}) == []


def test_a_word_that_is_only_a_field_name_does_not_count():
    design = good()                                     # has a "capabilities" key and an "audit" guardrail id, but no such words in any text
    assert [g["text"] for g in coverage.missing([{"text": "t", "any_of": ["capabilities"]}], design, None)] == ["t"]


def test_the_model_lists_the_must_haves_and_a_long_list_is_cut_to_twelve():
    items = [{"text": f"rule {i}", "any_of": [f"term {i}"]} for i in range(20)]
    out = coverage.extract(scripted_gateway({"free": [reply({"musthaves": items})]}), "a description")
    assert len(out) == 12 and out[0] == {"text": "rule 0", "any_of": ["term 0"]}


def test_a_model_that_never_returns_json_fails_the_step_not_the_run():
    with pytest.raises(StepFailed):
        coverage.extract(scripted_gateway({"free": [reply("no json"), reply("still none")]}), "a description")


def test_the_extraction_prompt_treats_the_visitor_text_as_data_and_asks_for_other_spellings():
    text = prompts.MUSTHAVES_SYSTEM
    assert text.startswith(prompts.UNTRUSTED) and "any_of" in text and "never" in text.lower() and "separators" in text


def test_a_sentence_that_joins_several_rules_is_split_into_one_must_have_each():
    assert "one rule per" in prompts.MUSTHAVES_SYSTEM.lower() and "never show" in prompts.MUSTHAVES_SYSTEM
