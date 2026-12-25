# blueprints/architect/fallback.py
"""The design a visitor gets when the model cannot draft one: the nearest ready design with their requirements, on a
topology the rules allow, with every control the rules ask for. Made by code and labelled as a starting point."""
import copy

from blueprints.architect.candidates import pin

PARTS = {"human_gate": {"id": "added-approval", "kind": "human_gate", "name": "Approval", "role": "a person approves each risky step"},
         "retrieval": {"id": "added-search", "kind": "retrieval", "name": "Document search", "role": "finds the passages an answer is based on",
                       "capabilities": ["read"]}}
GUARDS = {"input_filter": "Removes personal data before any model sees the text.", "output_filter": "Checks each answer before it leaves the system.",
          "audit_log": "Records every decision and every change with the person's name.", "rate_limit": "Limits requests, steps and spend.",
          "sandbox": "Runs outside code and calls in a closed environment.", "approval_gate": "A person approves each risky step."}


def starting_point(reference: dict | None, brief: dict, decision: dict) -> dict | None:
    if not reference or not isinstance(reference.get("components"), list):
        return None
    body = copy.deepcopy(reference)
    source = str(body.get("title") or "a ready design")
    allowed = decision["allowed_topologies"]
    body = pin(body, brief, body.get("topology") if body.get("topology") in allowed else decision["topology"])
    body["summary"] = f"A starting point from the ready design \"{source}\", set to your load, budget and risk."
    have = {x.get("kind") for x in [*body["components"], *(body.get("guardrails") or [])]}
    model = next((c["id"] for c in body["components"] if c.get("kind") == "model"), None)
    for kind in [m["kind"] for m in decision["mandatory"] if m["kind"] not in have]:
        if kind in PARTS:
            body["components"].append({"capabilities": [], "mitigations": [], **PARTS[kind]})
        elif kind in GUARDS:
            body["guardrails"] = [*(body.get("guardrails") or []), {"id": "added-" + kind.replace("_", "-"), "kind": kind,
                                                                      "protects": [model] if model else [], "description": GUARDS[kind]}]
    return body
