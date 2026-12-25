# web/blueprints_architect.py
"""The architect pages and API (spec §4.3, §7). Runs execute on background threads (core.agent.runs.Runner); the
browser follows a run over a same-origin event stream; a waiting run shows its questions, or its draft to approve; run pages are private
(noindex, no referrer) and deleted after 7 days, unless the visitor lets the finished design go to the Design history."""
import re
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field

from blueprints import design_page, living, samples
from blueprints.architect import clarify, render
from blueprints.architect.runs import FINISHED, STORE, LimitError, history, housekeep, in_history
from blueprints.patterns import load_patterns
from core.agent.stream import follow, response as stream_response
from core.db import connect
from web.blueprints_site import blueprints_only, draw, pricing
from web.security import client_ip, same_origin

router = APIRouter(dependencies=[Depends(blueprints_only)])
RUN_ID = re.compile(r"[0-9a-f]{32}")
STREAM_SECONDS = 180
HISTORY_PAGE = 24
PRIVATE = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer"}
STEPS = [("clarify", "Clarify"), ("musthaves", "Must-haves"), ("decide", "Decide"), ("ground", "Ground"), ("candidates", "Draft the design"),
         ("capacity", "Capacity"), ("record", "Decision record"), ("check", "Check"), ("fix", "Fix"),
         ("review", "Red team and review"), ("finish", "Finish")]
APPROVE_STEP = ("approve", "Your approval")          # shown only when the visitor asked to see the draft
HOW = [("Describe it", "A few sentences. The agent asks only questions that change the design."),
       ("It designs", "It drafts the system, checks cost and load, and writes the decisions down. You can leave and come back to its link."),
       ("It is checked", "Fixed rules and a second AI review test it. You always get a design; open points are listed. The design goes to Design history, or stays private if you ask for that.")]


class StartRun(BaseModel):
    description: str = Field(min_length=1, max_length=2000)
    consent: bool
    approval: bool = False                         # show the draft and wait before the final review
    listed: bool = False                           # the page told the visitor that the finished design is public and kept


class Answers(BaseModel):
    answers: dict[str, int] = Field(default_factory=dict)


class Decision(BaseModel):
    round: int
    action: Literal["approve", "change", "stop"]
    text: str = Field(default="", max_length=300)


class Refine(BaseModel):
    instruction: str = Field(min_length=1, max_length=300)


def sources(app) -> dict:
    s = app.state
    prices = pricing()
    return {"lint_context": {"trust_grades": living.grades_from_index(s.trust_index.index()),
                             "frameworks": set(s.radar_packages.packages()), "models": set(prices["models"])},
            "pricing": prices, "index_rows": s.blueprints_data.index()["blueprints"], "entry_for": s.blueprints_data.entry,
            "patterns": load_patterns()}


def _db(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        STORE.ensure_schema(conn)
        yield conn
    finally:
        conn.close()


def _ip_hash(request: Request, conn) -> str:
    return STORE.visitor_hash(conn, client_ip(request, request.app.state.settings.trust_proxy))


def _guard(request: Request) -> None:
    if not same_origin(request):
        raise HTTPException(403, "cross-site request refused")


def _run_or_404(conn, run_id: str) -> dict:
    run = STORE.get_run(conn, run_id) if RUN_ID.fullmatch(run_id) else None
    if run is None:
        raise HTTPException(404)
    return run


@router.get("/architect", response_class=HTMLResponse)
def architect_page(request: Request, conn=Depends(_db)):
    from web.app import render as page
    cfg = STORE.effective_config(conn, request.app.state.architect_config)     # with the limits set in the console
    available = cfg.enabled and STORE.is_enabled(conn) and STORE.day_spend(conn, time.time()) < cfg.daily_usd
    return page(request, "blueprints_ask.html", way="agent", available=available, samples=samples.SAMPLES, how=HOW, per_day=cfg.per_ip_day,
                free_model=bool(cfg.public_models), finished=STORE.showcases(conn, "passed")[:1])


def card(run: dict) -> dict | None:
    body = run["result"]["blueprint"]
    page = draw(design_page.page, body, record=run["result"].get("record"))
    kinds = [c["kind"] for c in body["components"]]
    models, sources, people = kinds.count("model"), len(kinds) - kinds.count("model") - kinds.count("human_gate"), kinds.count("human_gate")
    made_of = [f"{models} AI model{'s' * (models != 1)}", f"{sources} source{'s' * (sources != 1)} or tool{'s' * (sources != 1)}",
               "a person decides" if people else "no approval step"]
    return page and {"id": run["id"], "title": page["title"], "summary": page["summary"], "diagram": page["diagram"], "chips": page["chips"],
                     "made_of": ", ".join(made_of), "time": page["four"][1]["value"],
                     "cost": page["four"][0]["value"], "badge": render.badge(run["result"]), "passed": run["status"] == "passed",
                     "date": time.strftime("%d %b %Y", time.gmtime(run["created_at"])).lstrip("0")}


@router.get("/architect/history", response_class=HTMLResponse)
def history_page(request: Request, page: int = Query(1, ge=1, le=10_000), conn=Depends(_db)):
    from web.app import render as show
    found = history(conn, HISTORY_PAGE + 1, (page - 1) * HISTORY_PAGE)
    response = show(request, "blueprints_history.html", designs=[c for c in map(card, found[:HISTORY_PAGE]) if c], page=page,
                    older=len(found) > HISTORY_PAGE)
    response.headers.update(PRIVATE)
    return response


@router.post("/api/architect/runs")
def start_run(request: Request, body: StartRun, conn=Depends(_db)):
    _guard(request)
    if not body.consent:
        raise HTTPException(400, "Tick the box to confirm the description is not confidential.")
    text = body.description.strip()
    if not text:
        raise HTTPException(400, "Describe the system you want designed.")
    now = time.time()
    housekeep(conn, now)
    try:
        rid = STORE.create_checked(conn, request.app.state.architect_config,
                                   {"phase": "clarify", "description": text, "consent": True, "consent_at": now,
                                    "approval": body.approval, "listed": body.listed},
                                   "new", _ip_hash(request, conn), now)
    except LimitError as exc:
        raise HTTPException(exc.status, str(exc))
    request.app.state.architect_runner.start(rid)
    return {"id": rid}


@router.post("/api/architect/runs/{run_id}/answers")
def answer(run_id: str, request: Request, body: Answers, conn=Depends(_db)):
    _guard(request)
    run = _run_or_404(conn, run_id)
    r = run["result"] or {}
    if run["status"] != "waiting" or r.get("kind") == "approval":
        raise HTTPException(409, "This design is not waiting for answers.")
    try:
        profile, assumptions = clarify.apply_answers(r["profile"], r["known"], r["questions"], body.answers)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    inp = {**run["input"], "phase": "design", "title": r["title"], "use_case": r["use_case"], "profile": profile,
           "assumptions": assumptions}
    if not STORE.requeue(conn, run_id, inp):
        raise HTTPException(409, "This design is not waiting for answers.")
    request.app.state.architect_runner.start(run_id)
    return {"id": run_id}


@router.post("/api/architect/runs/{run_id}/decision")
def decide(run_id: str, request: Request, body: Decision, conn=Depends(_db)):
    _guard(request)
    housekeep(conn, time.time())                   # a draft that waited too long has ended, also when its page is still open
    run = _run_or_404(conn, run_id)
    r = run["result"] or {}
    if run["status"] != "waiting" or r.get("kind") != "approval":
        raise HTTPException(409, "This design is not waiting for a decision. Reload the page.")
    if body.round != r["round"]:
        raise HTTPException(409, "This is no longer the current draft. Reload the page.")
    text = body.text.strip()
    if body.action == "change":
        if r["changes_left"] < 1:
            raise HTTPException(409, "You have used both changes. Approve the draft or stop.")
        if not text:
            raise HTTPException(400, "Write what to change.")
    decision = {"round": r["round"], "draft": r["draft"], "action": body.action, "text": text}
    if not STORE.requeue(conn, run_id, {**run["input"], "decision": decision}):
        raise HTTPException(409, "This design is not waiting for a decision. Reload the page.")
    request.app.state.architect_runner.start(run_id)
    return {"id": run_id}


@router.post("/api/architect/runs/{run_id}/refine")
def refine(run_id: str, request: Request, body: Refine, conn=Depends(_db)):
    _guard(request)
    run = _run_or_404(conn, run_id)
    r = run["result"] or {}
    if run["status"] not in FINISHED or not r.get("blueprint"):
        raise HTTPException(409, "Only a finished design can be refined.")
    now = time.time()
    housekeep(conn, now)
    inp = {"phase": "design", "consent": run["input"].get("consent") is True, "title": r["brief"]["title"],
           "use_case": r["brief"]["use_case"], "profile": r["brief"]["profile"], "assumptions": r.get("assumptions") or [],
           "previous": r["blueprint"], "instruction": body.instruction.strip(), "parent": run_id, "listed": in_history(run)}
    if run["input"].get("description"):
        inp["description"] = run["input"]["description"]
    try:
        rid = STORE.create_checked(conn, request.app.state.architect_config, inp, "refine", _ip_hash(request, conn), now)
    except LimitError as exc:
        raise HTTPException(exc.status, str(exc))
    request.app.state.architect_runner.start(rid)
    return {"id": rid}


@router.get("/api/architect/runs/{run_id}/events")
async def events(run_id: str, request: Request, after: int = 0):
    db_path = request.app.state.settings.db_path
    conn = connect(db_path)
    try:
        STORE.ensure_schema(conn)
        _run_or_404(conn, run_id)
    finally:
        conn.close()
    header = request.headers.get("last-event-id", "")
    last = max(after, int(header)) if header.isdigit() else after
    return stream_response(follow(db_path, STORE, run_id, last, STREAM_SECONDS))


def _finished_result(conn, run_id: str) -> dict:
    run = _run_or_404(conn, run_id)
    if run["status"] not in FINISHED or not (run["result"] or {}).get("blueprint"):
        raise HTTPException(404)
    return run["result"]


@router.get("/architect/r/{run_id}.md", response_class=PlainTextResponse)
def download_markdown(run_id: str, conn=Depends(_db)):
    return PlainTextResponse(render.markdown(_finished_result(conn, run_id)), media_type="text/markdown",
                             headers={**PRIVATE, "Content-Disposition": f'attachment; filename="design-{run_id[:8]}.md"'})


@router.get("/architect/r/{run_id}.json")
def download_json(run_id: str, conn=Depends(_db)):
    return JSONResponse(render.export(_finished_result(conn, run_id)),
                        headers={**PRIVATE, "Content-Disposition": f'attachment; filename="design-{run_id[:8]}.json"'})


@router.get("/architect/r/{run_id}", response_class=HTMLResponse)
def run_page(run_id: str, request: Request, conn=Depends(_db)):
    from web.app import render as page
    housekeep(conn, time.time())
    run = _run_or_404(conn, run_id)
    log = STORE.events(conn, run_id)
    message = next((e["payload"].get("text") for e in reversed(log) if e["type"] == "error"), "This design stopped.")
    steps = [*STEPS[:-2], APPROVE_STEP, *STEPS[-2:]] if run["input"].get("approval") else STEPS
    res = run["result"] or {}
    done, body = run["status"] in FINISHED, res.get("blueprint")
    response = page(request, "blueprints_architect_run.html", run=run, steps=steps, events=log, message=message,
                    resumed=any(e["type"] == "resumed" for e in log),
                    public=in_history(run), run_cap=STORE.effective_config(conn, request.app.state.architect_config).run_usd,
                    view=render.view(res) if done else None, badge=render.badge(res) if done else "",
                    points=render.open_points(res) if done and run["status"] != "passed" else [],
                    design_page=draw(design_page.page, body, record=res.get("record")) if done and body else None,
                    finished=[] if done else STORE.showcases(conn, "passed")[:1])
    response.headers.update(PRIVATE)
    return response
