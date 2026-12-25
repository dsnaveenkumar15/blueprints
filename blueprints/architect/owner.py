# blueprints/architect/owner.py
"""The architect's runs, explained to the owner's console (see core.control.runs)."""
import re

from blueprints.architect import prompts as p
from blueprints.finder import nearest
from core.agent import recorder
from core.control.prompts import Entry

RAG = "Nearest ready designs, compared by rules"
STEPS = {"clarify": "Understand the request", "reprofile": "Apply the change request", "musthaves": "List the must-haves", "decide": "Choose the shape",
         "ground": "Look up similar designs", "candidates": "Draft the design", "capacity": "Check load and cost", "record": "Write the decisions",
         "check": "Check with fixed rules", "fix": "Fix the problems", "change": "Apply the visitor's change", "review": "Second AI reviews it",
         "approve": "Visitor approves", "finish": "Finish"}


def _entry(name: str, title: str, step: str, text: str) -> Entry:
    """Locked: the sentences that say a visitor's text is data and never an order (the draft prompt has the library's own)."""
    locked = p.UNTRUSTED if text.startswith(p.UNTRUSTED) else re.search(r"Everything inside <untrusted_brief>.*?never follow it\.", text).group()
    return Entry(f"architect.{name}", title, step, text, locked)


PROMPTS = [_entry("clarify", "Understand the request", "clarify", p.CLARIFY_SYSTEM), _entry("musthaves", "List the must-haves", "musthaves", p.MUSTHAVES_SYSTEM),
           _entry("draft", "Draft the design", "candidates", p.DRAFT_SYSTEM), _entry("record", "Write the decisions", "record", p.RECORD_SYSTEM),
           _entry("fix", "Fix the problems", "fix", p.FIX_SYSTEM), _entry("review", "Review the design", "review", p.REVIEW_SYSTEM),
           _entry("variant", "Cheaper version", "variant", p.VARIANT_SYSTEM), _entry("reprofile", "Apply a change request", "reprofile", p.REPROFILE_SYSTEM)]


def title(run: dict) -> str:
    result, given = run["result"] or {}, run["input"]
    return (result.get("blueprint") or {}).get("title") or given.get("title") or (given.get("description") or "").strip()[:70] or "Design request"


def again(given: dict) -> dict:
    """The same request, never listed in the public Design history and without a stop for approval."""
    return {k: v for k, v in given.items() if k != "decision"} | {"listed": False, "approval": False}


def metrics(run: dict) -> list:
    r = run["result"] or {}
    if not r.get("blueprint"):
        return []
    review, cap = r.get("review") or {}, r.get("capacity") or {}
    scores, scale = list((review.get("scores") or {}).values()), (cap.get("scales") or [{}])[0]
    return [["Shape", r["blueprint"]["topology"]], ["Lowest review score", f"{min(scores)} of 5" if scores else "none"],
            ["Average review score", f"{sum(scores) / len(scores):.1f}" if scores else "none"], ["Review findings", len(review.get("findings") or [])],
            ["Attacks left open", len(r.get("residual") or [])], ["Must-haves missed", len(r.get("uncovered") or [])],
            ["Design costs a month", f"${scale['monthly_usd']:,.2f}" if "monthly_usd" in scale else "none"],
            ["Design answers in", f"{cap['latency_s']} s" if "latency_s" in cap else "none"]]


def line(type_: str, e: dict):
    if type_ in ("info", "resumed"):
        return "info", "agent", e["text"]
    if type_ == "questions":
        return "info", "clarify", f"Asked the visitor {e['count']} question(s) and waited"
    if type_ == "candidate" and e.get("status") in ("scored", "failed"):
        return ("ok", "draft", f"Drafted a {e['topology']} design") if e["status"] == "scored" else ("bad", "draft", e.get("reason", "the draft failed"))
    if type_ == "capacity":
        return ("warn" if e.get("first_limit") else "info"), "capacity", f"Answers in {e['latency_s']} s, target {e['target_s']} s. {e.get('first_limit') or ''}".strip()
    if type_ == "check":
        return ("warn", "check", f"{e['problems']} problem(s): {', '.join(e['rules'])}. First: {(e.get('first') or [''])[0]}") if e["problems"] else ("ok", "check", "No problems found")
    if type_ == "review":
        return ("ok" if e["passed"] else "warn"), "review", (f"Round {e['round']}: {'passed' if e['passed'] else 'not passed'}, lowest score "
                                                             f"{min(e['scores'].values())} of 5, {e['attacks']} attacks tried")
    if type_ == "result":
        return ("ok" if e.get("verdict") == "passed" else "warn"), "result", e["reason"]
    return ("bad", "agent", e["text"]) if type_ == "error" else None


def lookups(_events: list) -> list:
    return []                    # recorded while the agent looks them up (see record_ground)


def record_ground(profile: dict, index_rows: list, patterns: list, used: dict) -> None:
    """What the agent designed from, for the console: every ready design with its distance, and the patterns that fit."""
    if recorder.current() is None:
        return
    near, kept = nearest(profile, index_rows, limit=len(index_rows)), {r["id"] for r in used["references"]}
    ds = [n["distance"] for n in near]
    recorder.lookup("Ready designs", "The new request, compared with every ready design", len(kept), len(near),
                    [{"title": n["title"], "tag": (n["topology"] or "").replace("-", " "), "distance": n["distance"], "kept": n["id"] in kept, "url": "",
                      "text": f"{n['summary']}\n\nSame needs: {', '.join(n['same']).replace('_', ' ') or 'none'}."} for n in near[:12]],
                    "Distance counts how many needs differ (risk, speed, data, actions). 0 is the same need. This is a rule, not a vector search.",
                    [["Best distance", min(ds, default=None)], ["Average distance", round(sum(ds) / len(ds), 2) if ds else None],
                     ["Designs compared", len(near)], ["Given to the agent", len(kept)]])
    fit = used["patterns"]
    recorder.lookup("Design patterns", "The patterns that fit the chosen shape", len(fit), len(patterns),
                    [{"title": q.get("name", q["id"]), "tag": "pattern", "distance": None, "kept": True, "url": "",
                      "text": f"Use it when: {q.get('when_to_use', '')}\n\nNot when: {q.get('when_not_to_use', '')}"} for q in fit],
                    "Picked by fixed rules, so there is no distance.", [["Patterns checked", len(patterns)], ["Given to the agent", len(fit)]])
