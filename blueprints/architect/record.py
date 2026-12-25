# blueprints/architect/record.py
"""The decision record (spec §3 step 7): context, decision, measured alternatives, trade-offs, targets, scaling,
rollout, rollback, open risks and an on-call runbook; plus the cheaper variant, itself a blueprint the linter checks."""
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints

from blueprints.architect import prompts
from blueprints.architect.candidates import pin
from blueprints.architect.consistency import RECORD_RULES
from blueprints.architect.llm import clip, clip_list, structured

Line = Annotated[str, clip(600), StringConstraints(min_length=1)]
RefId = Annotated[str, clip(41), StringConstraints(min_length=1)]


class Alternative(BaseModel):
    topology: Annotated[str, clip(40)]
    summary: Annotated[str, clip(600)]
    rejected_because: Annotated[str, clip(900)]


class Targets(BaseModel):
    latency_p95_s: float = Field(gt=0, le=86400)
    availability_pct: float = Field(ge=90, le=100)
    quality: Annotated[str, clip(400), Field(min_length=1)]


class Risk(BaseModel):
    text: Line
    failure_mode: RefId


class RunbookItem(BaseModel):
    failure_mode: RefId
    alert: Annotated[str, clip(400), StringConstraints(min_length=1)]
    meaning: Line
    first_action: Line


def _text(n: int):
    """An optional short text: a wrong type becomes empty, because a missing note must never cost the whole record."""
    return Annotated[str, BeforeValidator(lambda v: (v if len(v) <= n else v[:n - 1].rstrip() + "…") if isinstance(v, str) else "")]


class Notes(BaseModel):
    """What an architect adds beyond the structure: business, operations and delivery. Every field may stay empty."""
    goal: _text(200) = ""
    users: _text(200) = ""
    value: _text(200) = ""
    wrong: _text(200) = ""
    avoid: _text(200) = ""
    state: _text(200) = ""
    blast: _text(200) = ""
    final: _text(120) = ""
    residency: _text(160) = ""
    retention: _text(160) = ""
    rules: _text(160) = ""
    degraded: _text(200) = ""
    rto: _text(120) = ""
    rpo: _text(120) = ""
    rerun: _text(160) = ""
    drift: _text(160) = ""
    effort: _text(120) = ""
    team: _text(120) = ""
    undo: _text(160) = ""
    lockin: _text(160) = ""


class Choice(BaseModel):
    topic: _text(120) = ""
    chosen: _text(200) = ""
    instead: _text(200) = ""
    why: _text(300) = ""


def _dicts(n: int):
    return BeforeValidator(lambda v: [x for x in v if isinstance(x, dict)][:n] if isinstance(v, list) else [])


class Record(BaseModel):
    context: Annotated[str, clip(2500), Field(min_length=1)]
    decision: Annotated[str, clip(1800), Field(min_length=1)]
    alternatives: Annotated[list[Alternative], clip_list(3)] = Field(default_factory=list)
    trade_offs: Annotated[list[Line], clip_list(8)] = Field(min_length=1)
    targets: Targets
    scaling: Annotated[str, clip(1800), Field(min_length=1)]
    rollout: Annotated[list[Line], clip_list(6)] = Field(min_length=2)
    rollback: Annotated[str, clip(900), Field(min_length=1)]
    open_risks: Annotated[list[Risk], clip_list(8)] = Field(default_factory=list)
    runbook: Annotated[list[RunbookItem], clip_list(10)] = Field(min_length=1)
    notes: Annotated[Notes, BeforeValidator(lambda v: v if isinstance(v, (dict, Notes)) else {})] = Field(default_factory=Notes)
    decisions: Annotated[list[Choice], _dicts(5)] = Field(default_factory=list)


class Variant(BaseModel):
    blueprint: dict
    summary: Annotated[str, clip(900), Field(min_length=1)]
    changes: Annotated[list[Annotated[str, clip(400), StringConstraints(min_length=1)]], clip_list(6)] = Field(min_length=1)


def write(gateway, body: dict, cap: dict, alternatives: list[dict], assumptions: list[str], requirements: str | None = None) -> dict:
    payload = {"blueprint": body, "capacity": cap, "alternatives": alternatives, "assumptions": assumptions,
               "record_rules": RECORD_RULES}
    if requirements:
        payload["requirements_text"] = requirements
    rec = structured(gateway, "bulk", prompts.RECORD_SYSTEM, payload, Record).model_dump()
    extra = [a for a in rec["alternatives"] if a["topology"] not in {c["topology"] for c in alternatives}][:1]
    rec["alternatives"] = [Alternative.model_validate(a).model_dump() for a in alternatives] + extra
    return rec


def variant(gateway, body: dict, grounding: dict, brief_: dict) -> dict:
    out = structured(gateway, "bulk", prompts.VARIANT_SYSTEM, {"blueprint": body, "constraints": grounding["limits"]}, Variant)
    lean = pin(out.blueprint, {**brief_, "id": (brief_["id"] + "-lean")[:41], "title": (brief_["title"] + " (lean)")[:120]},
               body["topology"])
    return {"blueprint": lean, "summary": out.summary, "changes": list(out.changes)}
