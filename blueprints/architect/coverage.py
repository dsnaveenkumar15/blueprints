# blueprints/architect/coverage.py
"""Requirements coverage: the visitor's description is the specification, so what it states in checkable form (numbers
and limits, deadlines, regions, retention periods, 'must never' rules) is listed once by the model as must-haves, each
with a few literal strings a design that honours it would contain. Code then looks for those strings in the text of the
drafted design and its decision record; a must-have with none of them shown goes to the fix step in the visitor's own
words. A model only lists and spells; code decides, so a listed string can at worst make a check pass, never fail a design."""
import re
from typing import Annotated

from pydantic import BaseModel, Field

from blueprints.architect import prompts
from blueprints.architect.llm import clip, clip_list, structured

MAX_MUSTHAVES = 12


class Musthave(BaseModel):
    text: Annotated[str, clip(160), Field(min_length=1)]
    any_of: Annotated[list[Annotated[str, clip(60), Field(min_length=2)]], clip_list(6)] = Field(min_length=1)


class Musthaves(BaseModel):
    musthaves: Annotated[list[Musthave], clip_list(MAX_MUSTHAVES)] = Field(default_factory=list)


def extract(gateway, description: str) -> list[dict]:
    out = structured(gateway, "bulk", prompts.MUSTHAVES_SYSTEM, {"description": description}, Musthaves)
    return [m.model_dump() for m in out.musthaves]


def _norm(text: str) -> str:
    """Lower case, no thousands separators or currency marks, one kind of space: '₹2,00,000' and 'rs 200000' match."""
    t = text.lower().replace("₹", "rs ").replace("rs.", "rs ")
    t = re.sub(r"(?<=\d),(?=\d)", "", t)
    return re.sub(r"[\s_\-]+", " ", t).strip()


def _strings(node) -> list[str]:
    """Every text value of a design, never its field names (a word that is only a key does not show anything)."""
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for v in node.values() for s in _strings(v)]
    if isinstance(node, list):
        return [s for v in node for s in _strings(v)]
    return [str(node)] if isinstance(node, (int, float)) and not isinstance(node, bool) else []


def missing(musthaves: list[dict], blueprint: dict, record: dict | None) -> list[dict]:
    """The must-haves none of whose strings appears in the design or its decision record."""
    hay = _norm(" \n ".join(_strings(blueprint) + _strings(record or {})))
    return [m for m in musthaves if not any(_norm(t) and _norm(t) in hay for t in m["any_of"])]


def checks(gaps: list[dict]) -> list[dict]:
    """The gaps as consistency-check problems for the fix step."""
    return [{"rule": "requirements-coverage", "path": "requirements",
             "message": f"The description says: {g['text']} Nothing in the design shows it. Add it where it belongs (a component role, "
                        "a guardrail, a failure mode, the eval plan, the deployment notes or the record), with its own numbers and words."}
            for g in gaps]
