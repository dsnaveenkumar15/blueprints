"""What an architect asks about a design, in thirteen groups. Compare shows them side by side and the design page uses them topic
by topic. Each row says where it comes from: calculated, stated in the design, an assumption or a judgement."""
import re

from blueprints import advice
from blueprints.advice import plural, rate, seconds, usd
from blueprints.architect.capacity import capacity
from blueprints.decision import ACTING, decide
from blueprints.dossier import size
from blueprints.owasp import OWASP_LLM

CALC, STATED, ASSUMED, JUDGED = "Calculated", "Stated in the design", "Assumption", "Judgement"
WAITS = {"interactive": "a person waits", "near_real_time": "within half a minute", "batch": "nobody waits"}
DATA = {"pii": "Personal data", "regulated": "Regulated data", "internal": "Internal data", "public": "Public data"}
MAY = {"suggest": "Only suggest", "act_with_approval": "Act after approval", "act_autonomously": "Act alone, except risky steps"}
WHO = {"workflow": "Code", "router": "Code, after a model sorts the request", "orchestrator-workers": "A lead model plans, code runs the parts",
       "supervisor": "A lead agent, step by step", "evaluator-optimizer": "Code, after a second model checks", "autonomous": "The agent itself"}
SIZES = ("small", "mid-size", "large")


def target(share: float) -> dict:
    """Against the design's own limit: missed above it, tight over 80% of it."""
    return {"state": "missed", "label": "Missed"} if share > 1 else {"state": "tight", "label": "Tight"} if share > .8 else {"state": "met", "label": "Met"}


def done(ok: bool) -> dict:
    return {"state": "met", "label": "Met"} if ok else {"state": "missed", "label": "Missed"}


def words(text) -> str:
    return re.sub(r"\s*>=\s*", " at least ", re.sub(r"\s*<=\s*", " at most ", str(text))).strip()


def risky_actions(body: dict) -> tuple[int, int]:
    """Actions that change something, and how many of them have a control."""
    acts = [(c, cap) for c in body["components"] for cap in c.get("capabilities") or [] if cap in ACTING]
    return len(acts), sum(any(m["capability"] == cap for m in c.get("mitigations") or []) for c, cap in acts)


def groups(body: dict, d: dict, pricing: dict, now: float) -> list[dict]:
    p, n, cap = body["profile"], d["notes"], capacity(body, pricing, now)
    parts, guards, tests, failures = body["components"], body.get("guardrails") or [], body.get("eval_plan") or [], body["failure_modes"]
    one, ten, hundred = cap["scales"]
    budget, per_request, priced = p["budget_usd_month"], cap["per_request_usd"], cap["complete"] and cap["per_request_usd"] > 0
    share = cap["latency_s"] / cap["latency_target_s"]
    used = one["monthly_usd"] / budget if priced and budget else None
    ends = budget / (per_request * 30) if priced and budget else None
    top = max((s for s in cap["steps"] if s["usd"] is not None), key=lambda s: s["usd"], default=None)
    need = {m["kind"] for m in decide(p)["mandatory"]}
    have = {g["kind"] for g in guards} | {c["kind"] for c in parts}
    acts, controlled = risky_actions(body)
    models = sorted({size(c.get("model")) for c in parts if c["kind"] == "model"}, key=SIZES.index)
    calls = sum(s.get("calls", 1) for s in body["flow"])
    names = [OWASP_LLM.get(o, o) for o in sorted({t["owasp"] for t in body.get("threats") or []})]
    approach = advice.TOPOLOGY[body["topology"]][0]
    used_patterns = sum(x["use"] for x in d["patterns"])
    breaks = ("Response time" if share > 1 else "Budget" if hundred["over_budget"] else "Nothing up to 100x") if priced else "Not known"
    rows = [
        ("Business fit", None, n["goal"] or body["use_case"], [
            ("Goal", JUDGED, n["goal"]), ("Who uses it", JUDGED, n["users"]), ("How value is measured", JUDGED, n["value"]),
            ("Cost of a wrong answer", JUDGED, n["wrong"]), ("When not to use it", JUDGED, n["avoid"])]),
        ("Architecture", None, f"{d['style'].split(':')[0]}, {approach.lower()}", [
            ("Architecture style", JUDGED, d["style"]), ("Why not microservices", JUDGED, d["nomicro"]), ("Agent pattern", STATED, approach),
            ("Who decides the next step", STATED, WHO[body["topology"]]), ("Model calls per request", CALC, f"{calls:g}"),
            ("Model sizes", STATED, ", ".join(models)), ("Parts", CALC, f"{plural(len(parts), 'part')}, {plural(len(guards), 'guardrail')}"),
            ("Where state is kept", JUDGED, n["state"])]),
        ("Design patterns", None, f"{used_patterns} of {len(advice.PATTERNS)} used", [
            (name, JUDGED, {"yes": x["use"], "text": x["why"]}) for name, x in zip(advice.PATTERNS, d["patterns"])]),
        ("RAG and data", None, d["data"][0], [(name, JUDGED, v) for name, v in zip(advice.RAG_TOPICS, d["data"])]),
        ("Technology", None, f"{re.split('[:,]', d['technology'][0])[0]}, {re.split(',| and ', d['technology'][1])[0]}",
         [(name, JUDGED, v) for name, v in zip(advice.TECH_TOPICS, d["technology"])]),
        ("Quality targets", target(share), f"{seconds(cap['latency_s'])} of {seconds(cap['latency_target_s'])}", [
            ("Response time", CALC, seconds(cap["latency_s"])), ("Its target", STATED, f"{seconds(cap['latency_target_s'])}, {WAITS[p['latency']]}"),
            ("Share of the target used", CALC, f"{share:.0%}"), ("Availability", ASSUMED, n["availability"]),
            ("Main pass mark", STATED, words(f"{tests[0]['metric']} {tests[0]['threshold']}") if tests else "")]),
        ("Scale", None, f"Budget ends at {advice.num(ends / p['volume_per_day'])}x today's load" if ends else plural(p["volume_per_day"], "request") + " a day", [
            ("Requests a day", STATED, f"{p['volume_per_day']:,}"), ("Busiest hour, 1x", CALC, rate(one["peak_rps"])),
            ("Busiest hour, 10x", CALC, rate(ten["peak_rps"])), ("Busiest hour, 100x", CALC, rate(hundred["peak_rps"])),
            ("Requests in parallel, 100x", CALC, advice.num(hundred["concurrency"])), ("What breaks first", CALC, breaks)]),
        ("Cost", target(used) if used is not None else None,
         (f"{usd(one['monthly_usd'])} of {usd(budget)} a month" if budget else f"{usd(one['monthly_usd'])} a month") if cap["complete"] else "Not known: a model has no price", [
            ("Per request", CALC, usd(per_request) if cap["complete"] else ""), ("Per month, 1x", CALC, usd(one["monthly_usd"])),
            ("Per month, 10x", CALC, usd(ten["monthly_usd"])), ("Budget used", CALC, f"{used:.0%}" if used is not None else ""),
            ("Most expensive step", CALC, f"{top['id']}, {top['usd'] / per_request:.0%} of the cost" if top and priced else ""),
            ("Load where the budget ends", CALC, f"{ends:,.0f} requests a day" if ends else "")]),
        ("Security", done(controlled == acts), f"{controlled} of {plural(acts, 'risky action')} controlled" if acts else "It cannot change anything", [
            ("Actions that change something", CALC, str(acts or "None")), ("Actions with a control", CALC, f"{controlled} of {acts}" if acts else "None needed"),
            ("OWASP top 10 risks handled", STATED, ", ".join(names).capitalize() if names else ""), ("Kind of data", STATED, DATA[p["data_sensitivity"]]),
            ("Worst case if the model is tricked", JUDGED, n["blast"])]),
        ("Governance", done(need <= have), n["final"] or MAY[p["autonomy"]], [
            ("What the agent may do", STATED, MAY[p["autonomy"]]), ("Who takes the final decision", JUDGED, n["final"]),
            ("Required controls in place", CALC, f"{len(need & have)} of {len(need)}"),
            ("Audit log", STATED, "Yes" if "audit_log" in have else "Not required" if "audit_log" not in need else "Missing"),
            ("Where the data stays", ASSUMED, n["residency"]), ("How long it is kept", ASSUMED, n["retention"]), ("Rules to check", JUDGED, n["rules"])]),
        ("Reliability", done(all(f.get("mitigation") for f in failures)), f"{sum(bool(f.get('mitigation')) for f in failures)} of {plural(len(failures), 'failure case')} covered", [
            ("Failure cases with a control", CALC, f"{sum(bool(f.get('mitigation')) for f in failures)} of {len(failures)}"),
            ("When the model is down", JUDGED, n["degraded"]), ("Time to recover", ASSUMED, n["rto"]), ("Data that may be lost", ASSUMED, n["rpo"]),
            ("Way back", JUDGED, n["back"])]),
        ("AI quality", None, f"{plural(len(tests), 'test')} before release", [
            ("Tests before release", CALC, str(len(tests))), ("Pass marks", STATED, "; ".join(words(f"{t['metric']} {t['threshold']}") for t in tests)),
            ("Main test set", STATED, tests[0]["method"] if tests else ""), ("When tests run again", JUDGED, n["rerun"]), ("First sign of drift", JUDGED, n["drift"])]),
        ("Delivery", None, n["effort"] or plural(len(d["rollout"]), "rollout step"), [
            ("Effort to first release", ASSUMED, n["effort"]), ("People", ASSUMED, n["team"]), ("Hard to undo", JUDGED, n["undo"]),
            ("Vendor lock-in", JUDGED, n["lockin"]), ("First rollout step", JUDGED, n["first"])]),
    ]
    return [{"title": t, "status": s, "fact": fact, "rows": [{"label": a, "kind": k, "value": v} for a, k, v in r]} for t, s, fact, r in rows]
