"""What an architect adds to a design: business goal, style, patterns, technology, decisions, recovery, delivery and a drawn
diagram. The ready designs have it in one file each; a design from the AI agent gets the same shape from its own decision
record and from the fixed rules in advice.py. So both use one page."""
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, ValidationError

from blueprints import advice
from blueprints.architect.record import Notes
from blueprints.models import Id, Strict

HERE = Path(__file__).parent
Short = Annotated[str, StringConstraints(min_length=1, max_length=220)]
STRIP = ["Model gateway", "Audit log", "Tracing and cost", "Off switch"]


class ReadyNotes(Notes):
    model_config = {"extra": "forbid"}
    when: Short
    availability: Short
    back: Short
    first: Short


class Use(Strict):
    use: bool
    why: Short


class Decision(Strict):
    topic: Short
    chosen: Short
    instead: Short
    why: Short


class Node(Strict):
    id: Id
    col: int = Field(ge=0, le=4)
    row: float = Field(ge=0, le=6)
    kind: Literal["person", "code", "model", "human", "data", "tool"]
    name: Annotated[str, StringConstraints(min_length=1, max_length=24)]
    note: Annotated[str, StringConstraints(min_length=1, max_length=28)]


class Run(Strict):
    alert: Short
    action: Short


class Dossier(Strict):
    id: Id
    version: int = Field(ge=1)
    short: Short
    notes: ReadyNotes
    style: Short
    nomicro: Short
    patterns: list[Use] = Field(min_length=len(advice.PATTERNS), max_length=len(advice.PATTERNS))
    data: list[Short] = Field(min_length=len(advice.RAG_TOPICS), max_length=len(advice.RAG_TOPICS))
    technology: list[Short] = Field(min_length=len(advice.TECH_TOPICS), max_length=len(advice.TECH_TOPICS))
    decisions: list[Decision] = Field(min_length=4, max_length=6)
    nodes: list[Node] = Field(min_length=3, max_length=12)
    edges: list[tuple[Id, Id, int]] = Field(min_length=2, max_length=20)
    steps: list[Short] = Field(min_length=3, max_length=8)
    strip: list[Short] = Field(min_length=4, max_length=4)
    run: dict[Id, Run]
    rollout: list[Short] = Field(min_length=2, max_length=6)
    risks: list[Short] = Field(min_length=1, max_length=6)


def load(body: dict, directory: Path = HERE) -> dict | None:
    """The file that belongs to exactly this version of a ready design, or None: a text about another version must not appear."""
    try:
        d = Dossier.model_validate_json((directory / f"{body['id']}.json").read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError, KeyError):
        return None
    ids = {n.id for n in d.nodes}
    if d.id != body["id"] or d.version != body["version"] or not all(a in ids and b in ids for a, b, _ in d.edges) \
            or not set(d.run) <= {f["id"] for f in body["failure_modes"]}:
        return None
    return d.model_dump()


def from_rules(body: dict, record: dict | None = None) -> dict:
    """The same shape for any design: the diagram, style, patterns and technology by rule, the rest from its decision record."""
    p, rec = body["profile"], record or {}
    style, why = advice.style(p)
    nodes, edges, steps = draw(body)
    notes = {**{k: "" for k in ReadyNotes.model_fields}, **{k: v for k, v in (rec.get("notes") or {}).items() if v}}
    if rec:
        notes.update(availability=f"{rec['targets']['availability_pct']:g}%", back=rec["rollback"].rstrip("."), first=(rec["rollout"] or [""])[0])
    return {"id": body["id"], "version": body.get("version", 1), "short": body["title"], "notes": notes, "style": style, "nomicro": why,
            "patterns": [{"use": on, "why": w} for _, on, w in advice.patterns(p, body["topology"])], "data": [v for _, v in advice.data_plan(p)],
            "technology": [v for _, v in advice.technology(p)], "decisions": [d for d in rec.get("decisions") or [] if d.get("topic") and d.get("chosen")],
            "nodes": nodes, "edges": edges, "steps": steps, "strip": STRIP,
            "run": {r["failure_mode"]: {"alert": r["alert"], "action": r["first_action"]} for r in rec.get("runbook") or []},
            "rollout": rec.get("rollout") or [], "risks": [r["text"] for r in rec.get("open_risks") or []]}


def cut(text, n: int) -> str:
    text = str(text or "")
    return text if len(text) <= n else text[:n - 1].rstrip() + "…"


def draw(body: dict) -> tuple[list[dict], list[list], list[str]]:
    """A diagram of any design: request, service, first model, then the other models and people, then search and tools.
    Each part has the number of the step it does. A column shows at most five parts; the last box then counts the rest."""
    parts, p = [c for c in body.get("components") or [] if isinstance(c, dict) and c.get("id")], body["profile"]
    by = {c["id"]: c for c in parts}
    flow = [s["component"] for s in body.get("flow") or [] if s.get("component") in by]
    models = list(dict.fromkeys(flow)) or [c["id"] for c in parts if c.get("kind") == "model"][:1]
    gates = [c["id"] for c in parts if c.get("kind") == "human_gate"]
    acts = lambda c: bool(set(c.get("capabilities") or []) & advice.ACTING)  # noqa: E731
    outside = [c["id"] for c in parts if c.get("kind") in ("retrieval", "tool", "memory")]
    outside.sort(key=lambda i: acts(by[i]))                         # what only reads comes first, next to the models
    wait = p["latency"] != "interactive"
    guards = {g.get("kind") for g in body.get("guardrails") or [] if isinstance(g, dict)}
    filters = [advice.CONTROL[k].lower() for k in ("input_filter", "rate_limit") if k in guards]

    def box(i: str) -> tuple[str, str, str]:
        c = by[i]
        if c.get("kind") == "human_gate":
            return "human", cut(c.get("name"), 24), "a person decides"
        if c.get("kind") == "model":
            return "model", cut(c.get("name"), 24), f"{size(c.get('model'))} model"
        return "tool" if acts(c) else "data", cut(c.get("name"), 24), ("changes data" if acts(c) else "search" if c["kind"] == "retrieval" else "read only")

    def column(ids: list[str], limit: int = 5) -> list[tuple[str, tuple[str, str, str]]]:
        shown = [(i, box(i)) for i in ids[:limit if len(ids) <= limit else limit - 1]]
        return shown + ([(f"more-{ids[0]}"[:41], ("code", f"{len(ids) - limit + 1} more", "see the parts below"))] if len(ids) > limit else [])

    first, rest = models[:1], models[1:]
    middle, right = column(rest + gates), column(outside)
    rows = max(3, len(middle), len(right))
    spread = lambda n: [round((rows - 1) * (k + .5) / n, 2) if n < rows else float(k) for k in range(n)]  # noqa: E731
    centre = (rows - 1) / 2
    nodes = [("request", 0, centre, ("person", "Request", "from the user" if not wait else "from a system or user")),
             ("service", 1, centre, ("code", "Queue and worker" if wait else "Service", cut(", ".join(filters), 28) or "login"))]
    nodes += [(i, 2, centre, box(i)) for i in first]
    nodes += [(i, 3, r, b) for (i, b), r in zip(middle, spread(len(middle)))] + [(i, 4, r, b) for (i, b), r in zip(right, spread(len(right)))]
    drawn = {n[0] for n in nodes}
    fan = body["topology"] in ("router", "orchestrator-workers", "supervisor")
    order = [i for i in rest + gates if i in drawn]
    edges, last, step = [["request", "service", 1]], "service", 2
    if first:
        edges.append(["service", first[0], 2])
        last = first[0]
    for i in order:
        step += 1
        source = first[0] if first and (fan or last == first[0]) else last
        edges.append([source, i, step])
        last = i
    shown_gates = [g for g in gates if g in drawn]
    worker = next((i for i in rest if i in drawn), first[0] if first else "service")
    for i in outside:
        if i in drawn:
            edges.append([shown_gates[0] if acts(by[i]) and shown_gates else worker, i, 0])
    text = lambda i: cut(f"{by[i].get('name')}: {by[i].get('role')}".rstrip(".") + ".", 200)  # noqa: E731
    steps = ["The request arrives." + (f" The {' and the '.join(filters)} come{'s' if len(filters) == 1 else ''} first." if filters else "")]
    steps += [text(i) for i in [*first, *order]]
    return [{"id": i, "col": c, "row": r, "kind": k, "name": n or i, "note": t} for i, c, r, (k, n, t) in nodes], edges, steps


def size(model) -> str:
    m = str(model or "")
    return "large" if "opus" in m or "fable" in m else "mid-size" if "sonnet" in m else "small"
