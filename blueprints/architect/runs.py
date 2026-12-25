# blueprints/architect/runs.py
"""Architect runs: the shared run store under the 'architect' prefix (kept 7 days, or for good in the Design history;
a waiting run holds its visitor),
the two phases (clarify, then design), a gateway per run with its budgets, and what happens to runs a restart cut off
(they continue from their last saved step). Free models are used only after the
visitor's consent and below the day's free-call cap; the paid spend of both phases counts toward one run budget."""
import json
import os
import threading
import time

from blueprints.architect import candidates, checkpoints, clarify
from blueprints.architect.graph import GRAPH_VERSION, STEP_ERRORS, Context, run_design
from blueprints.architect.llm import StepFailed
from core.agent import recorder
from core.agent.config import AgentConfig, load_agent_config
from core.agent.gateway import Budget, BudgetExceeded, Gateway
from core.agent.runs import LimitError, RunStore  # noqa: F401

KEEP_DAYS = 7
WAIT_SECONDS = 1800
RETRY_WAIT_S = 3.0
UPDATED = "The app was updated while this design waited. Please start again."
MESSAGES = {"off": "The architect is switched off right now. Try again later.",
            "budget": "Today's design budget is used up. Designs resume at 00:00 UTC.",
            "one": "You already have a design in progress: one at a time.",
            "daily": "You have used your {n} designs for today.",
            "busy": "The architect is busy. Try again in a few minutes."}
FINISHED = ("passed", "not_ready")
KEPT = f"(showcase=1 OR (status IN {FINISHED} AND COALESCE(json_extract(input, '$.listed'), 0)=1))"


class DesignStore(RunStore):
    """A finished design in the Design history is never deleted. After 7 days every other run goes, and so does the text the
    visitor wrote for a kept one."""

    def expire(self, conn, now: float) -> None:
        cutoff = now - self.keep_days * 86400
        conn.execute(f"DELETE FROM architect_events WHERE run_id IN (SELECT id FROM architect_runs WHERE created_at<? AND NOT {KEPT})", (cutoff,))
        conn.execute(f"DELETE FROM architect_runs WHERE created_at<? AND NOT {KEPT}", (cutoff,))
        conn.execute("UPDATE architect_runs SET input=json_remove(input, '$.description') WHERE created_at<? AND showcase=0 "
                     "AND json_type(input, '$.description') IS NOT NULL", (cutoff,))


STORE = DesignStore("architect", KEEP_DAYS, holding=("queued", "running", "waiting"), interrupted="interrupted", id_bytes=16,
                 messages=MESSAGES)
DEFAULTS = dict(strong_effort="low", daily_usd=0.25, run_usd=0.20, run_tokens=1_500_000, run_tool_calls=1, run_seconds=900, per_ip_day=3,
                concurrent=2, queue=3, free_calls_day=900)


def load_config(env=os.environ) -> AgentConfig:
    cfg = load_agent_config("ARCHITECT_", env, **DEFAULTS)
    if env.get("ARCHITECT_RUN_SECONDS"):
        cfg.run_seconds = int(env["ARCHITECT_RUN_SECONDS"])
    return cfg


def roles(cfg: AgentConfig, free_ok: bool) -> dict[str, list[str]]:
    """The review model is the last backup for drafting; the drafting model never stands in as reviewer, so a review is
    either a second model's or missing."""
    bulk = (list(cfg.public_models) if free_ok else []) + list(cfg.fast_models)
    return {"bulk": bulk + [m for m in cfg.strong_models if m not in bulk], "review": list(cfg.strong_models)}


def make_gateway(cfg: AgentConfig, conn, run_id: str, emit, factory, consent: bool, spent=(0.0, 0)) -> Gateway:
    free_ok = consent and (not cfg.free_calls_day or STORE.calls_today(conn, time.time(), cfg.public_models) < cfg.free_calls_day)
    totals = {"usd": float(spent[0]), "tokens": int(spent[1])}
    lock = threading.Lock()                       # steps run side by side and share one database connection

    def on_usage(model, provider, usd, tokens):
        with lock:
            totals["usd"] += usd
            totals["tokens"] += tokens
            STORE.add_usage(conn, run_id, usd, tokens)
            emit("usage", {"model": model, "usd": round(usd, 6), "tokens": tokens, "free": model in cfg.public_models,
                           "total_usd": round(totals["usd"], 6), "total_tokens": totals["tokens"]})

    def day_guard():
        with lock:
            spent_today = STORE.day_spend(conn, time.time())
        if spent_today >= cfg.daily_usd:
            raise BudgetExceeded("daily budget reached")

    budget = Budget(cfg.run_usd, cfg.run_tokens, cfg.run_tool_calls, time.monotonic() + cfg.run_seconds)
    budget.add(float(spent[0]), int(spent[1]))
    prices = {**{m: (0.0, 0.0) for m in cfg.public_models}, **cfg.prices}
    return Gateway(roles(cfg, free_ok), factory, prices, budget, on_usage, day_guard)


def error_text(exc: Exception) -> str:
    if isinstance(exc, StepFailed):
        return "The model could not read the description. Please try rephrasing it."
    if isinstance(exc, BudgetExceeded):
        return "Today's design budget is used up. Designs resume at 00:00 UTC."
    return "The design failed. Please try again later."


def design(ctx: Context, inp: dict, saver=None, thread: str = "") -> dict:
    """The design phase from its beginning."""
    profile = inp["profile"]
    if inp.get("instruction"):
        try:
            with recorder.step("reprofile"):
                profile = clarify.reprofile(ctx.gateway, profile, inp["instruction"])
        except STEP_ERRORS:
            ctx.emit("info", {"text": "Kept the requirements as they were: the instruction could not be applied to them"})
    return run_design(ctx, {"brief": candidates.brief(inp["title"], inp["use_case"], profile),
                            "assumptions": inp.get("assumptions") or [], "previous": inp.get("previous"),
                            "instruction": inp.get("instruction"), "requirements": inp.get("description"),
                            "ask_approval": inp.get("approval") is True}, saver, thread)


def make_work(get_config, get_factory, get_sources):
    def work(conn, run_id, emit):
        cfg = STORE.effective_config(conn, get_config())     # the console's settings apply to this run
        run = STORE.get_run(conn, run_id)
        inp = dict(run["input"])
        gw = make_gateway(cfg, conn, run_id, emit, get_factory(cfg), inp.get("consent") is True,
                          spent=(run["cost_usd"], run["tokens"]))
        src = get_sources()
        ctx = Context(gateway=gw, emit=emit, lint_context=src["lint_context"], pricing=src["pricing"],
                      index_rows=src["index_rows"], entry_for=src["entry_for"], patterns=src["patterns"], retry_wait_s=RETRY_WAIT_S)
        thread = checkpoints.thread_id(run_id)
        with checkpoints.open_saver(conn) as saver:
            out = checkpoints.resume(ctx, saver, thread, inp.get("decision"))     # first: a saved design never pays for clarify again
            if out is None:
                if inp.get("phase") == "clarify":
                    emit("node", {"name": "clarify", "status": "start"})
                    try:
                        with recorder.step("clarify"):
                            c = clarify.clarify(gw, inp["description"])
                    except STEP_ERRORS:                      # a visitor who answers four questions still gets a design
                        c = clarify.unread()
                        emit("info", {"text": "The model could not read the description, so the agent asks its questions"})
                    emit("node", {"name": "clarify", "status": "end"})
                    if c["questions"]:
                        emit("questions", {"count": len(c["questions"])})
                        return "waiting", c
                    profile, assumptions = clarify.apply_answers(c["profile"], c["known"], [], {})
                    inp.update(phase="design", title=c["title"], use_case=c["use_case"], profile=profile, assumptions=assumptions)
                out = design(ctx, inp, saver, thread)
        if out.get("kind") == "approval":
            emit("info", {"text": "The draft passed every check. It waits for your decision."})
            return "waiting", out
        return out["verdict"], out
    return work


def housekeep(conn, now: float) -> None:
    STORE.expire(conn, now)
    STORE.expire_waiting(conn, now, WAIT_SECONDS)
    checkpoints.cleanup(conn, STORE.p)


def recover(conn, cfg: AgentConfig, now: float) -> list[str]:
    """At startup: put the runs the restart cut off back in the queue and return them for the caller to start; end the
    ones that may not continue, and the drafts that waited while the graph changed. Other waiting runs keep waiting."""
    for r in conn.execute(f"SELECT id, result FROM {STORE.p}_runs WHERE status='waiting'").fetchall():
        paused = json.loads(r["result"] or "{}")
        if paused.get("kind") == "approval" and paused["version"] != GRAPH_VERSION:
            STORE.add_event(conn, r["id"], "error", {"text": UPDATED}, now)
            STORE.finish(conn, r["id"], STORE.interrupted, None, "the graph changed while the draft waited", now)
    ids = STORE.resumable(conn, now)
    if ids and not STORE.accepting(conn, cfg, now):
        ids = []
    STORE.interrupt_running(conn, now, keep=ids)
    for run_id in ids:
        STORE.resume(conn, run_id, now)
    housekeep(conn, now)
    return ids


def in_history(run: dict) -> bool:
    return run["status"] in FINISHED and bool(run["showcase"] or run["input"].get("listed"))


def history(conn, limit: int, offset: int = 0) -> list[dict]:
    """The finished designs everyone can read, newest first."""
    rows = conn.execute(f"SELECT id FROM architect_runs WHERE {KEPT} AND status IN {FINISHED} AND json_type(result, '$.blueprint')='object' "
                        "ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset))
    return [STORE.get_run(conn, r["id"]) for r in rows.fetchall()]


def set_listed(conn, run_id: str, listed: bool) -> None:
    """The owner puts a finished design in the history, or takes it out (then it goes with the 7-day clean-up)."""
    conn.execute(f"UPDATE architect_runs SET input=json_set(input, '$.listed', json(?)), showcase=showcase AND ? WHERE id=? AND status IN {FINISHED}",
                 ("true" if listed else "false", int(listed), run_id))
