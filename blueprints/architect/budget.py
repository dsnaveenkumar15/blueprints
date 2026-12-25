# blueprints/architect/budget.py
"""Cost against the visitor's budget, checked by code before the paid review: two designs once failed all three review
rounds for a cost that arithmetic could see in the first draft. Code can also pick cheaper models; it never lowers the
token counts, because a design that fits only on paper is worse than one that says it does not fit."""
import copy

from blueprints.cost import DAYS_PER_MONTH, estimate


def max_per_request(profile: dict) -> float:
    return round(profile["budget_usd_month"] / (max(1, profile["volume_per_day"]) * DAYS_PER_MONTH), 6)


def gap(body: dict, pricing: dict, now: float) -> dict | None:
    """How far the design is over its budget, or None. A budget of 0 counts as "not stated"."""
    e = estimate(body, pricing, now)
    if not e["over_budget"]:
        return None
    top = max(e["steps"], key=lambda s: s["usd"])
    return {"monthly_usd": e["monthly_usd"], "budget_usd_month": e["budget_usd_month"], "per_request_usd": e["per_request_usd"],
            "max_per_request_usd": max_per_request(body["profile"]), "step": top["id"],
            "step_share": round(top["usd"] / e["per_request_usd"], 2)}


def problem(g: dict) -> dict:
    return {"rule": "cost-over-budget", "path": "flow",
            "message": f"The design costs ${g['monthly_usd']:,.0f} a month against a budget of ${g['budget_usd_month']:,}: "
                       f"${g['per_request_usd']:.4f} per request, and at most ${g['max_per_request_usd']:.4f} fits. The step {g['step']} is "
                       f"{g['step_share']:.0%} of it. Use a cheaper allowed model (see model_prices), fewer calls or fewer steps. "
                       "Keep every token count realistic, and never raise the budget."}


def _cheaper(model: str, pricing: dict) -> str | None:
    """The dearest model that is cheaper than this one: one step down, never to a self-hosted model."""
    here = pricing["models"][model]
    options = [(m["input_per_mtok"], name) for name, m in pricing["models"].items() if not m.get("self_hosted")
               and m["input_per_mtok"] < here["input_per_mtok"] and m["output_per_mtok"] < here["output_per_mtok"]]
    return max(options)[1] if options else None


def fit(body: dict, pricing: dict, now: float) -> tuple[dict, list[str]] | None:
    """The same design on cheaper models, the biggest saving first, with one note per changed part; None when no choice of
    models fits the budget."""
    out, first = copy.deepcopy(body), {c["id"]: c.get("model") for c in body["components"]}
    while estimate(out, pricing, now)["over_budget"]:
        spent = estimate(out, pricing, now)["per_request_usd"]
        best = None
        for c in out["components"]:
            lower = _cheaper(c["model"], pricing) if c.get("model") in pricing["models"] else None
            if not lower:
                continue
            old, c["model"] = c["model"], lower
            saved = spent - estimate(out, pricing, now)["per_request_usd"]
            c["model"] = old
            if saved > 0 and (best is None or saved > best[0]):
                best = (saved, c, lower)
        if best is None:
            return None
        best[1]["model"] = best[2]
    label = lambda m: pricing["models"][m].get("label", m)  # noqa: E731
    return out, [f"{c['name']} runs on {label(c['model'])} instead of {label(first[c['id']])} to stay inside the budget. Check its quality with the tests."
                 for c in out["components"] if c.get("model") != first[c["id"]]]
