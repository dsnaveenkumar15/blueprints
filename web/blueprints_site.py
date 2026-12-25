"""Blueprints planet pages. Data comes only from the current verified 'blueprints/library' release."""
import logging
import re
import time
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from blueprints import design_page, dossier, facts, samples
from blueprints.cost import load_pricing
from web.published import PublishedData

ID = re.compile(r"[a-z][a-z0-9-]{0,40}")
FILTERS = ("use_case", "risk", "topology")
EMPTY_INDEX = {"count": 0, "blueprints": [], "skipped": []}


def _d(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def normalise_entry(entry) -> dict | None:
    """Fill every field the templates read, so a sparse entry degrades to a sparse page. Never mutates the cache."""
    if not isinstance(entry, dict) or not isinstance(entry.get("body"), dict):
        return None
    body = entry["body"]
    if not isinstance(body.get("profile"), dict) or not all(isinstance(body.get(k), list)
                                                           for k in ("components", "flow", "failure_modes")):
        return None
    cost = {"per_request_usd": 0, "monthly_usd": None, "latency_s": 0, "volume_per_day": 0, "budget_usd_month": 0,
            "over_budget": False, "steps": [], "complete": False, "unpriced": [], "pricing": {}, "assumptions": [],
            **_d(entry.get("cost"))}
    decision = {"topology": body.get("topology"), "allowed_topologies": [], "mandatory": [], "patterns": [], "trace": [],
                **_d(entry.get("decision"))}
    return {**entry, "cost": cost, "decision": decision,
            "living": {**_d(entry.get("living")), "tools": _list(_d(entry.get("living")).get("tools")),
                       "frameworks": _list(_d(entry.get("living")).get("frameworks"))},
            "patterns": _list(entry.get("patterns")),
            "lint_now": {"ok": True, "errors": 0, "warnings": 0, "violations": [], **_d(entry.get("lint_now"))},
            "provenance": _d(entry.get("provenance")), "starter": _d(entry.get("starter")), "diagram": str(entry.get("diagram") or ""),
            "dossier": _d(entry.get("dossier")) or None, "refresh_pending": _d(entry.get("refresh_pending")) or None}


class BlueprintsData(PublishedData):
    PLANET, DATASET = "blueprints", "library"

    def index(self) -> dict:
        data = self._json("index.json", EMPTY_INDEX)
        if not isinstance(data, dict) or not isinstance(data.get("blueprints"), list):
            return EMPTY_INDEX
        rows = [b for b in data["blueprints"] if isinstance(b, dict) and ID.fullmatch(str(b.get("id", "")))]
        return {"count": len(rows), "blueprints": rows, "skipped": [s for s in data.get("skipped") or [] if isinstance(s, dict)]}

    def entry(self, blueprint_id: str) -> dict | None:
        if not ID.fullmatch(blueprint_id):
            return None
        return normalise_entry(self._json(f"blueprints/{blueprint_id}.json", None))

    def patterns(self) -> list[dict]:
        data = self._json("patterns.json", [])
        return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []

    def methodology(self) -> dict:
        return _d(self._json("methodology.json", {}))


def blueprints_only(request: Request) -> None:
    if request.state.planet != "blueprints":
        raise HTTPException(404)


router = APIRouter(dependencies=[Depends(blueprints_only)])
log = logging.getLogger(__name__)
MAX_COMPARED, MAX_COLUMNS = 4, 12
FIRST = ("support-agent", "docs-rag", "dispute-handling", "code-review-agent")        # the order in Compare
HOW = [("Describe it", "Say what the system should do, then check the fields."),
       ("Rules decide", "Fixed rules pick the approach, the limits and the controls. Every reason is shown."),
       ("Go deeper", "Open a near design, compare it, or hand your text to the AI agent.")]


@lru_cache(maxsize=1)
def pricing() -> dict:
    return load_pricing()


def draw(build, body: dict, extra: dict | None = None, record: dict | None = None):
    """The page or the compare column of one design, or None: a design with odd data shows less, it never breaks the page."""
    try:
        return build(body, extra or dossier.from_rules(body, record), pricing(), time.time())
    except Exception:
        log.exception("design %s cannot be drawn", body.get("id"))
        return None


def home(request: Request):
    from web.app import render   # local import: web.app includes this router
    index = request.app.state.blueprints_data.index()
    rows = index["blueprints"]
    options = {f: sorted({str(b[f]) for b in rows if b.get(f)}) for f in FILTERS}
    chosen = {f: request.query_params.get(f, "") for f in FILTERS}
    shown = [b for b in rows if all(not chosen[f] or str(b.get(f)) == chosen[f] for f in FILTERS)]
    return render(request, "blueprints_library.html", rows=shown, choices=rows, total=len(rows), options=options, chosen=chosen,
                  skipped=len(index["skipped"]))


@router.get("/b/{blueprint_id}", response_class=HTMLResponse)
def detail(blueprint_id: str, request: Request):
    from web.app import render
    data = request.app.state.blueprints_data
    entry = data.entry(blueprint_id)
    if entry is None:
        raise HTTPException(404)
    body = entry["body"]
    living = entry["living"]
    return render(request, "blueprints_detail.html", e=entry, b=body, page=draw(design_page.page, body, entry["dossier"]),
                  tools={t["component"]: t for t in living["tools"] if isinstance(t, dict) and "component" in t},
                  frameworks={f["component"]: f for f in living["frameworks"] if isinstance(f, dict) and "component" in f},
                  cost_data=cost_data(entry["cost"]))


@router.get("/patterns", response_class=HTMLResponse)
def patterns_page(request: Request):
    from web.app import render
    return render(request, "blueprints_patterns.html", patterns=request.app.state.blueprints_data.patterns())


def cost_data(cost: dict) -> dict:
    """What the slider script needs: priced steps with their inputs, and whether the estimate is complete."""
    steps = [s["inputs"] for s in cost["steps"] if isinstance(s, dict) and isinstance(s.get("inputs"), dict)]
    return {"steps": steps, "complete": bool(cost["complete"]) and len(steps) == len(cost["steps"]),
            "volume": cost["volume_per_day"], "budget": cost["budget_usd_month"]}


@router.get("/finder", response_class=HTMLResponse)
def finder_page(request: Request):
    from web.app import render
    return render(request, "blueprints_ask.html", way="find", samples=samples.SAMPLES, how=HOW)


STARTER_FILES = {"app.py": "app", "requirements.txt": "requirements", "README.md": "readme"}


@router.get("/b/{blueprint_id}/starter/{name}")
def starter_file(blueprint_id: str, name: str, request: Request):
    from fastapi.responses import PlainTextResponse
    entry = request.app.state.blueprints_data.entry(blueprint_id)
    key = STARTER_FILES.get(name)
    if entry is None or key is None or key not in entry["starter"]:
        raise HTTPException(404)
    return PlainTextResponse(str(entry["starter"][key]), headers={"Content-Disposition": f'attachment; filename="{name}"'})


def columns(entries: list[dict], chosen: list[str]) -> list[dict]:
    """One column for each published design; the page shows the chosen ones and the visitor ticks the others."""
    out = []
    for e in entries:
        groups = draw(facts.groups, e["body"], e["dossier"])
        if groups:
            extra = e["dossier"] or {}
            out.append({"id": e["id"], "short": extra.get("short") or e["title"], "when": _d(extra.get("notes")).get("when", ""),
                        "groups": groups, "on": e["id"] in chosen})
    return out


@router.get("/compare", response_class=HTMLResponse)
def compare_page(request: Request):
    """?d=id&d=id for two to four designs; the older ?a=id&b=id links still work."""
    from web.app import render
    data, query = request.app.state.blueprints_data, request.query_params
    published = [r["id"] for r in data.index()["blueprints"]]
    asked = list(dict.fromkeys(i for i in [*query.getlist("d"), query.get("a", ""), query.get("b", "")] if i))[:MAX_COMPARED]
    if any(i not in published for i in asked):
        raise HTTPException(404)
    # ponytail: every published design is a column in the page, at most 12; load them on demand when the library is larger
    order = sorted(published, key=lambda i: (i not in asked, FIRST.index(i) if i in FIRST else len(FIRST)))[:MAX_COLUMNS]
    chosen = asked if len(asked) > 1 else order[:3]
    entries = [e for e in (data.entry(i) for i in order) if e]
    return render(request, "blueprints_compare.html", designs=columns(entries, chosen))


@router.get("/custom")
def custom_page():
    """The page that drafted a design with the visitor's own API key was folded into the architect (2026-12-16)."""
    return RedirectResponse("/architect", status_code=301)
