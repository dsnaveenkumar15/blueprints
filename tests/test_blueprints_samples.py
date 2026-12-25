"""The samples in "Design my agent": what they promise is what the code gives, and they match the test-data guide."""
import html
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from blueprints import samples
from blueprints.advice import CONTROL, TOPOLOGY
from blueprints.decision import decide
from blueprints.models import Profile
from tests.test_blueprints_finder_web import app, blueprints  # noqa: F401  (fixture re-export)
from tests.test_blueprints_site import client, settings  # noqa: F401  (fixture re-export)

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "blueprints" / "test-data"
NODE = shutil.which("node")
COUNT = {0: "no", 1: "one", 2: "two", 4: "four"}


@pytest.mark.parametrize("sample", samples.SAMPLES, ids=lambda s: s["label"])
def test_a_sample_fills_every_field_and_the_rules_give_what_it_promises(app, sample):  # noqa: F811
    assert set(sample["profile"]) == set(Profile.model_fields) and 10 <= len(sample["text"]) <= 2000
    decision = decide(sample["profile"])
    assert decision["topology"] == sample["topology"] and [m["kind"] for m in decision["mandatory"]] == sample["controls"]
    assert f"{COUNT[len(sample['controls'])]} required control" in sample["instant"]
    answer = html.unescape(blueprints(app).post("/api/finder/answer", json=sample["profile"]).text)
    assert f"<h2>{TOPOLOGY[sample['topology']][0]}</h2>" in answer and all(CONTROL[c] in answer for c in sample["controls"])


def test_the_samples_match_the_test_data_guide():
    guide = (GUIDE / "README.md").read_text(encoding="utf-8")
    assert all(s["label"] in guide for s in samples.SAMPLES)
    assert samples.SAMPLES[-1]["text"] == (GUIDE / "design-mine-example.txt").read_text(encoding="utf-8").strip()


def test_both_ways_offer_the_same_samples_and_look_alike(settings):  # noqa: F811
    pages = [client(settings).get(p).text for p in ("/finder", "/architect")]
    for page, note in zip(pages, ("instant", "expect")):
        found = [json.loads(html.unescape(f)) for f in re.findall(r"class=\"chip ask-sample\" data-sample='([^']*)'>", page)]
        assert found == [{"text": s["text"], "note": s[note], "profile": s["profile"]} for s in samples.SAMPLES]
        assert 'id="ask-note" class="sample-note" role="status"' in page and page.count('class="flow"') == 1
    order = [[p.index(x) for x in ("<h1>Design my agent</h1>", 'class="ways"', 'id="ask-text"', "Try a sample", 'class="way"', "How it works")] for p in pages]
    assert all(o == sorted(o) for o in order)
    before = [re.sub(r' aria-current="page"| data-way="\w+"| id="(finder|arch)-form"| required|"note": .*?"profile"|<p class="notice">.*?</p>\n', "", p[p.index("<h1>"):p.index('<div class="way">')]) for p in map(html.unescape, pages)]
    assert before[0].split() == before[1].split()                                                    # the same page up to the fields of each way


HARNESS = """
const make = () => ({ value: "", checked: false, hidden: true, textContent: "", listeners: {}, children: ["old"], attrs: {},
  addEventListener(t, f) { this.listeners[t] = f; }, replaceChildren() { this.children = []; }, setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; } });
const names = %(fields)s, elements = {}; names.forEach(n => { elements[n] = make(); });
const boxes = ["read", "write", "exec", "network", "payment"].map(v => ({ ...make(), value: v, checked: true }));
const sent = []; global.fetch = (...a) => { sent.push(a); };
const kept = {}; global.sessionStorage = { getItem: k => kept[k] || null, setItem: (k, v) => { kept[k] = v; } };
const form = { ...make(), elements, querySelectorAll: () => boxes };
const byId = { "ask-text": make(), "ask-note": make(), "ask-status": make(), "answer": make(), "ask-prefill": make() };
const button = { ...make(), getAttribute: () => %(sample)s };
global.document = { getElementById: id => byId[id], querySelector: () => form, querySelectorAll: () => [button] };
require("./web/static/blueprints-ask.js");
button.listeners.click();
const out = { capabilities: boxes.filter(b => b.checked).map(b => b.value) };
%(flags)s.forEach(n => { out[n] = elements[n].checked; });
names.filter(n => !%(flags)s.includes(n)).forEach(n => { out[n] = elements[n].value; });
console.log(JSON.stringify({ out, text: byId["ask-text"].value, note: byId["ask-note"].textContent, kept: kept["bp-text"],
  old: byId.answer.children.length, marked: button.attrs["aria-current"], sent: sent.length }));
"""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_one_click_fills_the_whole_form_keeps_the_text_for_the_other_way_and_sends_nothing():
    s = samples.SAMPLES[0]
    flags = ["open_ended", "parallelizable", "knowledge", "quality_critical"]
    data = {"text": s["text"], "note": s["instant"], "profile": s["profile"]}
    code = HARNESS % {"fields": json.dumps([f for f in s["profile"] if f != "capabilities"]), "flags": json.dumps(flags), "sample": json.dumps(json.dumps(data))}
    got = json.loads(subprocess.run([NODE, "-e", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    assert got["out"] == {k: str(v) if isinstance(v, int) and not isinstance(v, bool) else v for k, v in s["profile"].items()}
    assert got["text"] == got["kept"] == s["text"] and got["note"] == s["instant"] and got["old"] == 0 and got["sent"] == 0 and got["marked"] == "true"
