"""The samples in the pages: what they promise is what the code gives, and they match the test-data guide."""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from blueprints import samples
from blueprints.decision import decide
from blueprints.models import Profile
from tests.test_blueprints_finder_web import app, blueprints  # noqa: F401  (fixture re-export)
from tests.test_blueprints_site import build_release, client, settings  # noqa: F401  (fixture re-export)

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "blueprints" / "test-data"
NODE = shutil.which("node")


@pytest.mark.parametrize("sample", samples.FINDER, ids=lambda s: s["label"])
def test_a_finder_sample_fills_every_field_and_gives_what_it_promises(app, sample):  # noqa: F811
    assert set(sample["profile"]) == set(Profile.model_fields) and 10 <= len(sample["text"]) <= 1000
    decision = blueprints(app).post("/api/finder", json=sample["profile"]).json()["decision"]
    assert decision["topology"] == sample["topology"] and [m["kind"] for m in decision["mandatory"]] == sample["controls"]
    assert sample["topology"] in sample["expect"] and all(c in sample["expect"] for c in sample["controls"])
    if not sample["controls"]:
        assert "no required controls" in sample["expect"]


def test_the_refund_sample_shows_the_rule_that_rules_out_an_autonomous_agent():
    trace = decide(samples.FINDER[1]["profile"])["trace"]
    assert any(t["rule"] == "high-risk-no-autonomy" for t in trace)


def test_the_samples_match_the_test_data_guide():
    guide = (GUIDE / "README.md").read_text(encoding="utf-8")
    assert all(s["text"] in guide for s in samples.FINDER)
    assert samples.DESIGN[-1]["text"] == (GUIDE / "design-mine-example.txt").read_text(encoding="utf-8").strip()
    assert all(len(s["text"]) <= 2000 for s in samples.DESIGN)


def test_the_finder_page_carries_the_samples_as_buttons_with_a_live_line(settings):  # noqa: F811
    page = client(settings).get("/finder").text
    found = re.findall(r"<button type=\"button\" class=\"chip finder-sample\" data-sample='([^']*)'>", page)
    assert [json.loads(html.unescape(f))["profile"] for f in found] == [s["profile"] for s in samples.FINDER]
    assert 'id="sample-note" class="sample-note" role="status"' in page


def test_the_architect_page_offers_every_sample_and_what_to_look_at(settings):  # noqa: F811
    page = html.unescape(client(settings).get("/architect").text)
    for s in samples.DESIGN:
        assert f'data-text="{s["text"]}" data-expect="{s["expect"]}">{s["label"]}</button>' in page
    assert 'id="arch-expect" class="sample-note" role="status"' in page


def test_compare_offers_ready_pairs_that_differ_where_the_sample_says(settings):  # noqa: F811
    assert "Try a ready comparison" not in client(settings).get("/compare").text      # nothing published yet
    build_release(settings)
    chooser = client(settings).get("/compare").text
    for s in samples.COMPARE:
        assert f'href="/compare?a={s["a"]}&amp;b={s["b"]}"' in chooser and s["expect"] not in chooser
        page = html.unescape(client(settings).get(f"/compare?a={s['a']}&b={s['b']}").text)
        assert s["expect"] in page
        for label in s["differs"]:
            assert label.lower() in s["expect"] and f'<tr class="differs"><th>{label}</th>' in page, (s["label"], label)
        assert ('<tr class="differs"><th>Topology</th>' in page) is ("same topology" not in s["expect"])
    assert chooser.count(" selected") == 1                                             # the second list starts on another design


HARNESS = """
const make = () => ({ value: "", checked: false, textContent: "", listeners: {}, children: ["old"],
  addEventListener(t, f) { this.listeners[t] = f; }, replaceChildren() { this.children = []; }, append() {} });
const names = %(fields)s, elements = {}; names.forEach(n => { elements[n] = make(); });
const boxes = ["read", "write", "exec", "network", "payment"].map(v => ({ ...make(), value: v, checked: true }));
const sent = []; global.fetch = (...a) => { sent.push(a); };
const byId = { "finder-form": { ...make(), elements, querySelectorAll: () => boxes }, "describe": { ...make(), elements: { text: make() } },
  "finder-result": make(), "sample-note": make(), "describe-status": make() };
const button = { ...make(), getAttribute: () => %(sample)s };
global.document = { getElementById: id => byId[id], querySelectorAll: () => [button], createElement: make };
require("./web/static/blueprints-finder.js");
button.listeners.click();
const out = { capabilities: boxes.filter(b => b.checked).map(b => b.value) };
%(flags)s.forEach(n => { out[n] = elements[n].checked; });
names.filter(n => !%(flags)s.includes(n)).forEach(n => { out[n] = elements[n].value; });
console.log(JSON.stringify({ out, text: byId.describe.elements.text.value, note: byId["sample-note"].textContent,
  old: byId["finder-result"].children.length, sent: sent.length }));
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_one_click_fills_the_whole_finder_form_and_sends_nothing():
    s = samples.FINDER[1]
    flags = ["open_ended", "parallelizable", "knowledge", "quality_critical"]
    code = HARNESS % {"fields": json.dumps([f for f in s["profile"] if f != "capabilities"]), "flags": json.dumps(flags),
                      "sample": json.dumps(json.dumps(s))}
    got = json.loads(subprocess.run([NODE, "-e", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout)
    assert got["out"] == {k: str(v) if isinstance(v, int) and not isinstance(v, bool) else v for k, v in s["profile"].items()}
    assert got["text"] == s["text"] and s["expect"] in got["note"] and got["old"] == 0 and got["sent"] == 0
