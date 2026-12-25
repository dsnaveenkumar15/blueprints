"""One page for every design, ready or new: diagram, steps, four numbers, then topics that open on click. Plain data; the template
blueprints_parts.html draws it. A topic with nothing to say is left out, so older and thinner designs still get a clean page."""
from blueprints import advice
from blueprints.advice import CONTROL, TOPOLOGY, num, plural, rate, seconds, usd
from blueprints.architect.capacity import capacity
from blueprints.cost import estimate
from blueprints.decision import decide
from blueprints.dossier import cut, size
from blueprints.facts import groups, words
from blueprints.owasp import OWASP_LLM

W, H, COL, ROW, LEFT, TOP = 172, 54, 216, 82, 6, 12        # the diagram's box and grid, in SVG units
RUNS_ON = {"retrieval": "search", "tool": "outside system", "human_gate": "a person", "memory": "storage"}
FINAL = {"suggest": ("The reader", "the agent only suggests"), "act_with_approval": ("A person", "approves before it acts"),
         "act_autonomously": ("The agent", "a person for risky steps")}


def table(head: list[str], rows: list) -> dict | None:
    return {"table": {"head": head, "rows": [list(r) for r in rows]}} if rows else None


def text(value: str, label: str = "") -> dict | None:
    return {"text": value, "label": label} if value else None


def fold(title: str, sub: str, *blocks, key: str = "") -> dict | None:
    kept, waiting = [], None
    for b in blocks:                                    # a heading only stays when something follows it
        if b and "heading" in b:
            waiting = b
        elif b:
            kept += [waiting, b] if waiting else [b]
            waiting = None
    return {"title": title, "sub": sub, "blocks": kept, "key": key} if kept else None


def heading(value: str) -> dict:
    return {"heading": value}


def bullets(items, ordered: bool = False) -> dict | None:
    items = [i for i in items if i]
    return {"list": items, "ordered": ordered} if items else None


def diagram(d: dict) -> dict:
    """Positions only, so the template draws and escapes. An edge in one column is a straight line, others are curves."""
    at = {n["id"]: (LEFT + n["col"] * COL, round(TOP + n["row"] * ROW, 1)) for n in d["nodes"]}
    lines, marks = [], []
    for a, b, step in d["edges"]:
        (ax, ay), (bx, by) = at[a], at[b]
        if ax == bx:
            down = by > ay
            x1, y1, x2, y2 = ax + W / 2, ay + (H if down else 0), bx + W / 2, by + (-7 if down else H + 7)
            path, tip = f"M{x1:g},{y1:g} L{x2:g},{y2:g}", f"M{x2 - 5:g},{y2:g} h10 l-5,{7 if down else -7} z"
        else:
            x1, y1, x2, y2 = ax + W, ay + H / 2, bx - 7, by + H / 2
            m = (x1 + x2) / 2
            path, tip = f"M{x1:g},{y1:g} C{m:g},{y1:g} {m:g},{y2:g} {x2:g},{y2:g}", f"M{x2:g},{y2 - 5:g} v10 l7,-5 z"
        lines.append({"path": path, "tip": tip})
        if step:
            marks.append({"x": round((x1 + x2) / 2, 1), "y": round((y1 + y2) / 2, 1), "n": step})
    bottom = round(max(y for _, y in at.values()) + H + 18, 1)
    each = (4 * COL + W - 30) / 4
    names = {n["id"]: n["name"] for n in d["nodes"]}
    return {"w": 4 * COL + W + 12, "h": bottom + 34, "lines": lines, "marks": marks, "bottom": bottom, "each": round(each, 1),
            "boxes": [{"x": at[n["id"]][0], "y": at[n["id"]][1], "kind": n["kind"], "name": n["name"], "note": n["note"]} for n in d["nodes"]],
            "strip": [{"x": round(LEFT + k * (each + 10), 1), "text": s} for k, s in enumerate(d["strip"])],
            "alt": "Architecture: " + "; ".join(f"{names[a]} to {names[b]}" for a, b, _ in d["edges"])}


def pattern_table(rows) -> dict:
    return table(["Pattern", "Use it", "Why"], [[{"text": n, "note": advice.PATTERNS[n]}, {"yes": on}, why]
                                                for n, on, why in sorted(rows, key=lambda r: not r[1])])


def answer(a: dict) -> dict:
    """The instant answer as the same kind of data."""
    fits = [f["label"].split()[0].lower() for f in a["fit"] if f["fits"]]
    limit = "no budget given" if a["max_per_request"] is None else f"to stay inside {usd(a['budget'])} a month"
    money = lambda v: "no limit given" if v is None else usd(v)  # noqa: E731
    four = [("Highest cost per request", money(a["max_per_request"]), limit),
            ("Load at the busiest hour", a["peak"].capitalize(), plural(a["volume"], "request").replace(str(a["volume"]), f"{a['volume']:,}", 1) + " a day"),
            ("Required controls", str(len(a["controls"]) or "None"), ", ".join(c.lower() for c, _ in a["controls"]) or "nothing here needs one"),
            ("Models that fit the budget", "All sizes" if len(fits) == 3 else (" and ".join(fits).capitalize() or "None"), "estimate from the nearest design")]
    return {"name": a["name"], "say": a["say"], "topology": a["topology"], "four": [{"label": x, "value": v, "note": n, "status": None} for x, v, n in (four if a["fit"] else four[:3])], "folds": [f for f in (
        fold("Options rejected, and why", plural(len(a["rejected"]), "option"), table(["Option", "Reason"], a["rejected"])),
        fold("Architecture style and design patterns", a["style"][0], text(a["style"][1], a["style"][0] + "."), pattern_table(a["patterns"])),
        fold("RAG and data", a["data"][0][1].split(".")[0].split(",")[0], table(["Topic", "Recommendation"], a["data"])),
        fold("Technology", "a starting point", table(["Topic", "Recommendation"], a["technology"])),
        fold("Load and cost limits", "at 1x, 10x and 100x",
             table(["Volume", "Requests a day", "Busiest hour", "Highest cost per request"],
                   [[f"{x['scale']}x", f"{x['volume']:,}", x["peak"], money(x["max_per_request"])] for x in a["load"]]),
             {"small": "The busiest hour is taken as 3 times the average." + (f" The monthly budget stays at {usd(a['budget'])}." if a["budget"] else "")}),
        fold("Which model size fits", "all sizes fit" if len(fits) == 3 else (f"{' and '.join(fits)} fit" + "s" * (len(fits) == 1) if fits else "none fits"),
             table(["Model", "Per request", "Per month", "Budget"], [[f["label"], usd(f["per_request"]), usd(f["monthly"]),
                   {"state": "met", "label": "Fits"} if f["fits"] else {"state": "missed", "label": "Too expensive"}] for f in a["fit"]]),
             {"small": f"Assumption: your system uses as many tokens as the nearest design, {a['fit_from']}."} if a["fit"] else None) if a["fit"] else None,
        fold("Required controls, and why", plural(len(a["controls"]), "control"), table(["Control", "Reason"], a["controls"])
             or text("These requirements do not need an extra control.")),
        fold("Main risks", f"{len(a['risks'])} of the OWASP top 10 for LLM apps", table(["Risk", "What to do"], a["risks"])),
        fold("Questions to settle first", plural(len(a["questions"]), "question"), bullets(a["questions"])),
        fold("Nearest ready designs", a["nearest"][0]["title"] if a["nearest"] else "",
             {"links": [{"href": f"/b/{n['id']}", "text": n["title"], "after": f", {n['approach'].lower()}. Same: "
                         f"{', '.join(n['same']).replace('_', ' ') or 'little'}."} for n in a["nearest"]]} if a["nearest"] else None)) if f]}


def page(body: dict, d: dict, pricing: dict, now: float) -> dict:
    g = {x["title"]: x for x in groups(body, d, pricing, now)}
    p, n, cap, est = body["profile"], d["notes"], capacity(body, pricing, now), estimate(body, pricing, now)
    parts, guards = body["components"], body.get("guardrails") or []
    names = {c["id"]: c["name"] for c in parts}
    control = {**names, **{x["id"]: CONTROL.get(x["kind"], x["kind"]) for x in guards}}
    flow = {s["id"]: s for s in body["flow"]}
    approach, meaning = TOPOLOGY[body["topology"]]
    style = d["style"].split(":")[0]
    price = lambda v: usd(v) if cap["complete"] else "not known"  # noqa: E731

    def kind_table(title: str, only: tuple = ()) -> dict | None:
        return table(["Topic", "Answer", "Kind"], [[r["label"], r["value"], {"muted": r["kind"]}] for r in g[title]["rows"]
                                                   if r["value"] and (not only or r["label"] in only)])

    failures = [[f["description"], *((d["run"][f["id"]]["alert"], d["run"][f["id"]]["action"]) if f["id"] in d["run"]
                                     else (f"Stopped by: {control.get(f['mitigation'], f['mitigation']).lower()}", "No alert, seen in the weekly report"))]
                for f in body["failure_modes"]]
    budget = p["budget_usd_month"]
    who, how = FINAL[p["autonomy"]]
    four = [{"label": "Cost", "value": price(cap["scales"][0]["monthly_usd"]), "status": g["Cost"]["status"],
             "note": f"a month, target {usd(budget)}" if budget else "a month"},
            {"label": "Response time", "value": seconds(cap["latency_s"]), "status": g["Quality targets"]["status"], "note": f"target {seconds(cap['latency_target_s'])}"},
            {"label": "Load", "value": f"{p['volume_per_day']:,}", "status": None, "note": "requests a day" if p["volume_per_day"] != 1 else "request a day"},
            {"label": "Final decision", "value": who, "status": None, "note": cut(n["final"].split(",")[0], 40) or how}]
    what = [fold("Business goal", n["goal"], kind_table("Business fit")),
            fold("Why this architecture", f"{style}, {approach.lower()}", text(d["nomicro"].rstrip(".") + ".", f"{d['style']}."), text(meaning, approach + "."),
                 heading("Options rejected"), table(["Option", "Reason"], advice.rejected(decide(p)))),
            fold("Main decisions", f"{plural(len(d['decisions']), 'decision')} with {'its reason' if len(d['decisions']) == 1 else 'their reasons'}",
                 table(["Decision", "Chosen", "Instead of", "Why"], [[x["topic"], x["chosen"], x["instead"], x["why"]] for x in d["decisions"]]))]
    built = [fold("Design patterns", g["Design patterns"]["fact"], pattern_table([(x, y["use"], y["why"]) for x, y in zip(advice.PATTERNS, d["patterns"])])),
             fold("RAG and data", d["data"][0].split(".")[0], table(["Topic", "Choice"], list(zip(advice.RAG_TOPICS, d["data"])))),
             fold("Technology", "framework, tools, hosting", table(["Topic", "Choice"], list(zip(advice.TECH_TOPICS, d["technology"])))),
             fold("Parts and controls", f"{plural(len(parts), 'part')}, {plural(len(guards), 'guardrail')}",
                  table(["Part", "Job", "Runs on"], [[c["name"], c["role"], f"{size(c['model'])} model" if c.get("model") else RUNS_ON.get(c["kind"], c["kind"])] for c in parts]),
                  heading("Guardrails"), table(["Control", "What it does"], [[CONTROL.get(x["kind"], x["kind"]), x["description"]] for x in guards]))]
    steps = [[s["id"], names.get(flow[s["id"]]["component"], flow[s["id"]]["component"]), f"{flow[s['id']].get('calls', 1):g}",
              f"{flow[s['id']]['input_tokens']:,} / {flow[s['id']]['output_tokens']:,}", usd(s["usd"]), seconds(s["latency_s"]) if s["latency_s"] is not None else "not known"]
             for s in est["steps"]]
    runs = [fold("Load and cost", g["Scale"]["fact"],
                 table(["Volume", "Requests a day", "Busiest hour", "At the same time", "Per month"],
                       [[f"{s['scale']}x", f"{s['volume_per_day']:,}", rate(s["peak_rps"]), num(s["concurrency"]), price(s["monthly_usd"])] for s in cap["scales"]]),
                 heading("Cost of one request, step by step"), table(["Step", "Part", "Calls", "Tokens in / out", "Cost", "Time"], steps),
                 {"small": (f"{usd(cap['per_request_usd'])} per request. " if cap["complete"] else "") + f"Prices of {pricing['as_of']}. Token counts are estimates."}, key="cost"),
            fold("Security", g["Security"]["fact"],
                 table(["Risk (OWASP top 10 for LLM apps)", "Where", "Control", "Note"],
                       [[OWASP_LLM.get(t["owasp"], t["owasp"]), names.get(t["component"], t["component"]), control.get(t["mitigation"], t["mitigation"]), t.get("note") or ""]
                        for t in body.get("threats") or []]), text(n["blast"], "Worst case if the model is tricked:")),
            fold("Governance and compliance", n["rules"] or g["Governance"]["fact"], kind_table("Governance")),
            fold("Failures and recovery", g["Reliability"]["fact"], kind_table("Reliability"), heading("What to do when it happens"),
                 table(["Failure", "Alert", "First action"], failures)),
            fold("Quality tests and monitoring", g["AI quality"]["fact"],
                 table(["Test", "How", "Pass mark"], [[words(t["metric"]).capitalize(), t["method"], words(t["threshold"])] for t in body.get("eval_plan") or []]),
                 text(n["rerun"], "Tests run again:"), text(n["drift"], "First sign of drift:"),
                 heading("What is measured all the time"), bullets([str(o)[:1].upper() + str(o)[1:] for o in body.get("observability") or []]))]
    live = [fold("Rollout", plural(len(d["rollout"]), "step"), bullets(d["rollout"], ordered=True), text(n["back"], "Way back:")),
            fold("Effort, people and open risks", n["effort"], kind_table("Delivery", ("Effort to first release", "People", "Hard to undo", "Vendor lock-in")),
                 heading("Open risks"), bullets(d["risks"]))]
    return {"title": body["title"], "summary": body["summary"], "chips": [approach, style, f"{p['risk']} risk".capitalize()], "diagram": diagram(d), "steps": d["steps"], "four": four,
            "sections": [{"title": t, "folds": [f for f in folds if f]} for t, folds in (("What and why", what), ("How it is built", built), ("How it runs", runs), ("How it goes live", live))
                         if any(folds)]}
