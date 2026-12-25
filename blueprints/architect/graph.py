# blueprints/architect/graph.py
"""The architect's design graph (spec §3 steps 3-12, lean form) on LangGraph: decide, ground, draft one design, model
capacity, write the decision record, check and fix until the linter and the consistency checks are clean, then one
paid review that also attacks the design. A visitor who asked to see the draft approves, changes or stops it between
the last clean check and that review: the graph pauses there and continues from its checkpoint. Code nodes compute;
model nodes go through the gateway. Every node reports to `emit`, which powers the live trace. A model step that fails
is tried once more; if it fails again the run ends with the best design it has, or with a starting point made by rules
(fallback.py). A run never crashes and never claims a pass it did not get."""
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from blueprints.architect import alternatives, budget, candidates, consistency, coverage, fallback, fix, owner, record, review
from blueprints.architect.capacity import capacity
from blueprints.architect.ground import ground
from blueprints.architect.llm import StepFailed
from blueprints.cost import estimate
from blueprints.decision import decide
from blueprints.diagram import to_mermaid
from core.agent import tracing
from core.agent.gateway import BudgetExceeded

GRAPH_VERSION = 2           # raise it whenever a node or a state field changes: checkpoints of another version are not used
MAX_FIX_ROUNDS = 4
MAX_REVIEW_ROUNDS = 3
MAX_COVERAGE_ROUNDS = 2     # the times a missing must-have is sent to the fix step; after that it is listed as not shown
MAX_COST_ROUNDS = 2         # the times a cost over budget is sent to the fix step; after that code picks cheaper models
MAX_CHANGES = 2             # the changes a visitor may ask for while approving the draft
STEP_ERRORS = (BudgetExceeded, RuntimeError, StepFailed)
NODES = ("musthaves", "decide", "ground", "candidates", "capacity", "record", "check", "fix", "approve", "change", "review", "finish")


class State(TypedDict, total=False):
    brief: dict
    assumptions: list
    previous: dict | None
    instruction: str | None
    requirements: str | None
    musthaves: list | None
    coverage_rounds: int
    uncovered: list
    decision: dict
    grounding: dict
    scores: list
    alternatives: list
    chosen_alt: bool
    body: dict
    record: dict | None
    capacity: dict
    problems: list
    check_open: int
    fix_rounds: int
    review: dict | None
    review_rounds: int
    best: dict | None
    best_pass: dict | None
    top: dict | None
    cost_rounds: int
    fallback: str | None
    note: str
    ask_approval: bool
    approved: bool
    changes: int
    change_text: str | None
    change_note: str
    result: dict


@dataclass
class Context:
    gateway: object
    emit: Callable[[str, dict], None]
    lint_context: dict
    pricing: dict
    index_rows: list = field(default_factory=list)
    entry_for: Callable = lambda _id: None
    patterns: list = field(default_factory=list)
    clock: Callable[[], float] = time.time
    retry_wait_s: float = 0.0


def _reason(exc: Exception) -> str:
    if isinstance(exc, BudgetExceeded):
        return str(exc)
    if isinstance(exc, StepFailed):
        return str(exc) or "the model returned invalid output twice"
    return "the model service failed"


def _again(ctx: Context, fn, *args):
    """A failed step gets one more try after a short wait: most provider errors last seconds. Spent budgets do not come back."""
    try:
        return fn(*args)
    except BudgetExceeded:
        raise
    except (RuntimeError, StepFailed) as first:
        ctx.emit("info", {"text": f"That step failed ({_reason(first)}). Trying once more."})
        time.sleep(ctx.retry_wait_s)
        try:
            return fn(*args)
        except StepFailed:
            raise
        except RuntimeError:
            raise first from None


def _rank(r: dict) -> list:
    """Orders reviewed versions: a pass first, then fewer blocking findings, then the weakest area, then the total."""
    scores = list(r["scores"].values())
    return [r["passed"], -sum(f["blocking"] for f in r["findings"]), min(scores), sum(scores)]


def _timed(ctx: Context, name: str, fn):
    def node(state: State) -> dict:
        ctx.emit("node", {"name": name, "status": "start"})
        t = time.monotonic()
        with tracing.node(name):
            out = fn(state)
        ctx.emit("node", {"name": name, "status": "end", "ms": int((time.monotonic() - t) * 1000)})
        return out
    return node


def _safe(fn, *args, default=None):
    try:
        return fn(*args)
    except Exception:                      # a raw body one engine cannot read must not hide the rest of the result
        return default


def pause(state: dict) -> dict:
    """What the visitor decides on: plain data for the waiting page. `round` and `draft` (a fingerprint of the design)
    tie a decision to exactly this draft, so an old one can never be applied to another."""
    body, cap = state["body"], state["capacity"]
    changes = state.get("changes", 0)
    return {"kind": "approval", "version": GRAPH_VERSION, "round": changes + 1, "changes_left": MAX_CHANGES - changes,
            "draft": hashlib.sha256(json.dumps([body, state.get("record")], sort_keys=True).encode()).hexdigest()[:16],
            "title": body["title"], "summary": body["summary"], "topology": body["topology"],
            "components": [{"id": c["id"], "kind": c["kind"], "role": c["role"], "uses": c.get("model") or c.get("tool_ref") or ""}
                           for c in body["components"]],
            "monthly_usd": cap["scales"][0]["monthly_usd"], "budget_usd_month": body["profile"]["budget_usd_month"],
            "latency_s": cap["latency_s"], "latency_target_s": cap["latency_target_s"],
            "uncovered": state.get("uncovered") or [], "notice": state.get("change_note") or ""}


def build_graph(ctx: Context, checkpointer=None):
    gw = ctx.gateway

    def musthaves_node(state):
        items = state.get("musthaves") or []
        if state.get("requirements") and not items:
            try:
                items = coverage.extract(gw, state["requirements"])
                ctx.emit("info", {"text": f"{len(items)} must-have(s) taken from the description"})
            except STEP_ERRORS as exc:     # unchecked must-haves are a weaker design check, not a failed run
                ctx.emit("info", {"text": f"Could not list the must-haves, so they are not checked: {_reason(exc)}"})
        return {"musthaves": items, "coverage_rounds": 0, "uncovered": []}

    def decide_node(state):
        d = decide(state["brief"]["profile"])
        ctx.emit("info", {"text": f"Topology {d['topology']}; {len(d['mandatory'])} mandatory control(s)"})
        return {"decision": d, "fix_rounds": 0, "review_rounds": 0, "problems": [], "check_open": 0, "note": "", "review": None, "best": None, "best_pass": None,
                "top": None, "cost_rounds": 0, "fallback": None,
                "alternatives": alternatives.from_decision(d)}

    def ground_node(state):
        g = ground(state["brief"]["profile"], state["decision"], ctx.index_rows, ctx.entry_for, ctx.patterns,
                   ctx.lint_context, ctx.pricing)
        ctx.emit("info", {"text": f"Grounded in {len(g['references'])} published design(s) and {len(g['patterns'])} pattern(s)"})
        owner.record_ground(state["brief"]["profile"], ctx.index_rows, ctx.patterns, g)
        return {"grounding": g}

    def candidates_node(state):
        d, previous = state["decision"], state.get("previous")
        topology = d["topology"]
        if previous and previous.get("topology") in d["allowed_topologies"]:
            topology = previous["topology"]               # a refine keeps the design's shape unless the rules now forbid it
        ctx.emit("candidate", {"topology": topology, "status": "drafting"})
        try:
            body = _again(ctx, candidates.draft, gw, topology, state["brief"], d, state["grounding"], previous,
                          state.get("instruction"), state.get("requirements"))
        except STEP_ERRORS as exc:
            note = _reason(exc)
            ctx.emit("candidate", {"topology": topology, "status": "failed", "reason": note})
            ready = next(iter(state["grounding"]["references"]), None)
            start = previous or fallback.starting_point(ready and ready["blueprint"], state["brief"], d)
            return {"note": note, "body": start, "fallback": None if start is None else "" if previous else ready["title"]}
        s = candidates.score(body, ctx.lint_context, ctx.pricing, ctx.clock())
        ctx.emit("candidate", {**s, "status": "scored"})
        return {"body": body, "scores": [s], "chosen_alt": topology != d["topology"]}

    def capacity_node(state):
        cap = capacity(state["body"], ctx.pricing, ctx.clock())
        ctx.emit("capacity", {"latency_s": cap["latency_s"], "target_s": cap["latency_target_s"], "first_limit": cap["first_limit"]["text"]})
        return {"capacity": cap}

    def record_node(state):
        try:
            rec = _again(ctx, record.write, gw, state["body"], state["capacity"], state["alternatives"], state.get("assumptions") or [],
                         state.get("requirements"))
        except STEP_ERRORS as exc:          # a missing record is a check problem the fix loop can address
            return {"record": None, "note": _reason(exc)} if isinstance(exc, BudgetExceeded) else {"record": None}
        return {"record": rec}

    def check_node(state):
        body, rec, now, cost_rounds = state["body"], state.get("record"), ctx.clock(), state.get("cost_rounds", 0)
        over = _safe(budget.gap, body, ctx.pricing, now)
        if over and cost_rounds >= MAX_COST_ROUNDS:
            fitted = _safe(budget.fit, body, ctx.pricing, now)
            if fitted:
                body, over = fitted[0], None
                if rec:
                    rec = {**rec, "trade_offs": [*rec["trade_offs"][:8 - min(3, len(fitted[1]))], *fitted[1][:3]]}
                ctx.emit("info", {"text": f"Code chose cheaper models for {len(fitted[1])} part(s) to meet the budget"})
        cap = capacity(body, ctx.pricing, now)
        checks = (consistency.lint_problems(body, ctx.lint_context, bool(state.get("chosen_alt")))
                  + consistency.check(body, rec, cap, None, ctx.lint_context, ctx.pricing, ctx.clock()))
        if over and cost_rounds < MAX_COST_ROUNDS:
            checks, cost_rounds = [*checks, budget.problem(over)], cost_rounds + 1
        gaps = coverage.missing(state.get("musthaves") or [], body, rec)
        rounds = state.get("coverage_rounds", 0)
        extra = []
        if gaps and rounds < MAX_COVERAGE_ROUNDS:
            extra, rounds = coverage.checks(gaps), rounds + 1
        checks = checks + extra
        ctx.emit("check", {"problems": len(checks), "rules": sorted({c["rule"] for c in checks})[:12],
                           "first": [f"{c['path']}: {c['message'][:110]}" for c in checks[:3]]})
        out = {"body": body, "record": rec, "cost_rounds": cost_rounds, "capacity": cap, "problems": fix.from_checks(checks), "check_open": len(checks),
               "coverage_rounds": rounds, "uncovered": [g["text"] for g in gaps]}
        if not checks:
            out["best"] = {"body": body, "record": rec}
        return out

    def fix_node(state):
        try:
            body, rec = _again(ctx, fix.run, gw, state["body"], state.get("record"), state["problems"], state["brief"],
                               state["body"]["topology"], state["grounding"]["limits"], state.get("requirements"))
        except STEP_ERRORS as exc:
            return {"note": _reason(exc), "fix_rounds": state["fix_rounds"] + 1}
        ctx.emit("info", {"text": f"Fix round {state['fix_rounds'] + 1}: addressed {len(state['problems'])} problem(s)"})
        return {"body": body, "record": rec, "fix_rounds": state["fix_rounds"] + 1}

    def approve_node(state):
        decision = interrupt(pause(state))          # LangGraph runs this node again on resume: nothing before this line may act
        ctx.emit("node", {"name": "approve", "status": "end"})
        if decision["action"] == "approve":
            ctx.emit("info", {"text": "You approved the draft. The final review starts."})
            return {"approved": True}
        if decision["action"] == "stop":
            return {"note": "you stopped at the draft, before the final review"}
        return {"change_text": decision["text"]}

    def change_node(state):
        out = {"changes": state.get("changes", 0) + 1, "change_text": None, "fix_rounds": 0}
        wish = [{"path": "design", "problem": f"The visitor asks for this change: {state['change_text']}",
                 "fix": "make this one change and keep every other part of the design"}]
        try:
            body, rec = fix.run(gw, state["body"], state.get("record"), wish, state["brief"], state["body"]["topology"],
                                state["grounding"]["limits"], state.get("requirements"))
        except BudgetExceeded as exc:
            return {**out, "note": _reason(exc)}
        except STEP_ERRORS as exc:
            ctx.emit("info", {"text": f"Your change could not be made ({_reason(exc)}). The earlier draft is kept."})
            return {**out, "change_note": "Your last change could not be made, so this is the earlier draft."}
        if (body, rec) == (state["body"], state.get("record")):
            ctx.emit("info", {"text": "Your change altered nothing in the draft."})
            return {**out, "change_note": "Your last change altered nothing in the draft."}
        ctx.emit("info", {"text": "The draft was reworked for your change. It is checked again."})
        return {**out, "body": body, "record": rec, "change_note": "This draft was reworked for your last change. Check it before you approve."}

    def review_node(state):
        over = _safe(budget.gap, state["body"], ctx.pricing, ctx.clock())
        try:
            r = _again(ctx, review.run, gw, state["body"], state["record"], state["capacity"], state.get("assumptions") or [], over)
        except STEP_ERRORS as exc:
            return {"note": _reason(exc), "review_rounds": state["review_rounds"] + 1}
        ctx.emit("review", {"scores": r["scores"], "passed": r["passed"], "round": state["review_rounds"] + 1,
                            "attacks": len(r["attacks"])})
        out = {"review": r, "review_rounds": state["review_rounds"] + 1,
               "problems": [] if r["clean"] else review.problems(r), "fix_rounds": 0}
        kept, top = state.get("best_pass"), state.get("top")
        if top is None or _rank(r) >= _rank(top["review"]):
            out["top"] = {"body": state["body"], "record": state["record"], "review": r}
        if r["passed"] and not over and (kept is None or r["clean"] or not kept["review"]["clean"]):
            out["best_pass"] = {"body": state["body"], "record": state["record"], "review": r, "round": state["review_rounds"] + 1}
        return out

    def finish_node(state):
        r = state.get("review") or None
        now = ctx.clock()
        over = _safe(budget.gap, state["body"], ctx.pricing, now) if state.get("body") else None
        # a pass needs clean checks, a cost inside the budget and a passing review; high attacks left open are residual risks
        passed = not over and bool(state.get("body")) and not state.get("note") and not state.get("check_open") and bool(r and r["passed"])
        best, kept, top = state.get("best"), state.get("best_pass"), state.get("top")
        chosen = {"body": state.get("body"), "record": state.get("record")} if passed else top or best or {
            "body": state.get("body"), "record": state.get("record")}
        if not passed and top:                       # the best version the review saw, with the review that belongs to it
            r = top["review"]
        earlier = False
        if not passed and kept:                      # a version that already passed review beats a later one that did not
            chosen, r, passed, earlier = kept, kept["review"], True, True
        body = chosen["body"]
        if earlier:
            reason = (f"Passed the architect review on round {kept['round']}; later changes did not improve it, so that "
                      "version is shown.")
        elif passed:
            reason = "Passed the linter, the consistency checks and the architect review (which also attacked the design)."
        elif state.get("fallback"):
            reason = (f"The AI model could not draft a design ({state['note']}). This starting point was made by fixed rules from the ready "
                      f"design {state['fallback']}. Start again later for a design of your own.")
        elif state.get("fallback") == "":
            reason = f"The change could not be made ({state['note']}). This is your earlier design."
        elif state.get("note"):
            reason = f"Stopped early: {state['note']}."
        elif over and r and r["passed"]:
            reason = "The architect review passed, but the design costs more than the budget."
        elif r and not r["passed"] and state.get("review_rounds", 0) >= MAX_REVIEW_ROUNDS:
            reason = "The architect review still has open points after three rounds. This is the best version it saw."
        elif state.get("check_open"):
            reason = f"{state['check_open']} check problem(s) remained after the fix rounds."
        else:
            reason = "The architect review did not pass."
        if state.get("uncovered"):
            reason += " Not shown in the design: " + " ".join(state["uncovered"])
        result = {"verdict": "passed" if passed else "not_ready", "reason": reason, "brief": state["brief"],
                  "assumptions": state.get("assumptions") or [], "blueprint": body, "record": chosen.get("record"),
                  "variant": None, "variant_cost": None, "fallback": state.get("fallback") or None, "check_open": state.get("check_open") or 0,
                  "budget_gap": _safe(budget.gap, body, ctx.pricing, now) if body else None,
                  "capacity": _safe(capacity, body, ctx.pricing, now) if body else None,
                  "cost": _safe(estimate, body, ctx.pricing, now) if body else None,
                  "diagram": _safe(to_mermaid, body, default="") if body else "",
                  "musthaves": [m["text"] for m in state.get("musthaves") or []], "uncovered": state.get("uncovered") or [],
                  "review": r, "redteam": (r or {}).get("attacks") or [], "residual": (r or {}).get("residual") or [], "alternatives": state.get("alternatives") or [],
                  "scores": state.get("scores") or [], "problems": state.get("problems") or [], "decision": state.get("decision")}
        ctx.emit("result", {"verdict": result["verdict"], "reason": reason})
        return {"result": result}

    def after_candidates(state):
        return "capacity" if state.get("body") and not state.get("note") else "finish"

    def after_record(state):
        return "finish" if state.get("note") else "check"

    def after_check(state):
        if state.get("note"):
            return "finish"
        if state["problems"]:
            return "fix" if state["fix_rounds"] < MAX_FIX_ROUNDS else "finish"
        r = state.get("review")
        if r is None and state.get("ask_approval") and not state.get("approved"):
            return "approve"
        if r is None or (not r["clean"] and state["review_rounds"] < MAX_REVIEW_ROUNDS):
            return "review"
        return "finish"

    def after_fix(state):
        return "finish" if state.get("note") else "check"

    def after_approve(state):
        if state.get("note"):
            return "finish"
        return "review" if state.get("approved") else "change"

    def after_review(state):
        if state.get("note"):
            return "finish"
        if state["review"]["clean"] or state["review_rounds"] >= MAX_REVIEW_ROUNDS:
            return "finish"
        return "fix"

    g = StateGraph(State)
    for name, fn in (("musthaves", musthaves_node), ("decide", decide_node), ("ground", ground_node), ("candidates", candidates_node),
                     ("capacity", capacity_node), ("record", record_node), ("check", check_node), ("fix", fix_node),
                     ("change", change_node), ("review", review_node), ("finish", finish_node)):
        g.add_node(name, _timed(ctx, name, fn))
    g.add_node("approve", approve_node)             # not timed: it runs twice, and the log would show its start twice
    g.add_edge(START, "musthaves")
    g.add_edge("musthaves", "decide")
    g.add_edge("decide", "ground")
    g.add_edge("ground", "candidates")
    g.add_conditional_edges("candidates", after_candidates, ["capacity", "finish"])
    g.add_edge("capacity", "record")
    g.add_conditional_edges("record", after_record, ["check", "finish"])
    g.add_conditional_edges("check", after_check, ["fix", "approve", "review", "finish"])
    g.add_conditional_edges("approve", after_approve, ["change", "review", "finish"])
    g.add_conditional_edges("change", after_fix, ["check", "finish"])
    g.add_conditional_edges("fix", after_fix, ["check", "finish"])
    g.add_conditional_edges("review", after_review, ["fix", "finish"])
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


def advance(app, given, thread: str = "") -> dict:
    """Run the graph until it ends or pauses: the result, or the pause (kind "approval"). With a thread every step is
    saved before the next one starts, so a crash repeats at most the step it hit."""
    config, extra = {"recursion_limit": 150}, {}
    if thread:
        config["configurable"], extra = {"thread_id": thread}, {"durability": "sync"}
    out = app.invoke(given, config, **extra)
    paused = out.get("__interrupt__")                # a pause is returned, not raised
    return paused[0].value if paused else out["result"]


def run_design(ctx: Context, inputs: dict, saver=None, thread: str = "") -> dict:
    return advance(build_graph(ctx, saver), dict(inputs), thread)
