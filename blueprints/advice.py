"""An architect's first answer to any requirements, from fixed rules and arithmetic: the "Find a ready design" way. No model
is called. Every function takes the requirements profile, so the AI agent's design pages use the same recommendations."""
import copy

from blueprints.architect.alternatives import from_decision
from blueprints.architect.capacity import PEAK_FACTOR, SCALES
from blueprints.cost import DAYS_PER_MONTH, estimate
from blueprints.decision import ACTING, RULES, decide
from blueprints.finder import nearest
from blueprints.owasp import OWASP_LLM

TOPOLOGY = {
    "workflow": ("Fixed steps", "The steps are fixed in code. The model works inside a step."),
    "router": ("Router", "One step sorts the request, then a fixed path handles it."),
    "orchestrator-workers": ("Lead and workers", "A lead model splits the work, and workers do the parts at the same time."),
    "supervisor": ("Supervisor", "A lead agent decides which specialist works next."),
    "evaluator-optimizer": ("Writer and checker", "One model writes, a second one checks, until it is good enough."),
    "autonomous": ("Autonomous agent", "One agent decides every next step itself."),
}
CONTROL = {"human_gate": "A person approves", "input_filter": "Input filter", "output_filter": "Output filter", "audit_log": "Audit log",
           "rate_limit": "Rate limit", "sandbox": "Sandbox", "approval_gate": "Approval step", "retrieval": "Document search"}
LOOPS = {"orchestrator-workers", "supervisor", "evaluator-optimizer", "autonomous"}
PRIVATE = {"pii", "regulated"}
PATTERNS = {
    "Circuit breaker": "stop calling a part that keeps failing", "Retry with a limit": "try again a few times, with pauses",
    "Idempotency key": "a repeated call has an effect only once", "Queue": "work waits in line, nothing is lost",
    "Outbox": "save the change and its message together", "Saga": "undo earlier steps when a later one fails",
    "Bulkhead": "one slow part cannot use up everything", "Cache": "do not pay twice for the same work",
    "Backup model": "a second model when the first is down", "Human approval": "a person says yes first",
    "Ports and adapters": "outside systems can be replaced", "Off switch": "stop the agent without a release",
}
RAG_TOPICS = ("RAG type", "Vector database", "Embedding model", "Reranker", "How text is cut", "Access rights", "Main database",
              "What is cached", "Memory")
TECH_TOPICS = ("Agent framework", "Service", "Tools for the agent", "Model access", "Login and rights", "Queue product", "Hosting",
               "Tracing", "Way to release")
SIZES = (("claude-haiku-5-5", "Small model"), ("claude-sonnet-5-6", "Mid-size model"), ("claude-opus-5-6", "Large model"))


# --- how numbers are written -------------------------------------------------------------------------------------------
def usd(v) -> str:
    if v is None:
        return "not known"
    if v >= 100 or v == 0:
        return f"${v:,.0f}"
    if v >= 1:
        return f"${v:.2f}"
    return f"${v:.3f}" if v >= .01 else f"${v:.4f}" if v >= .0001 else "under $0.0001"


def num(v: float) -> str:
    return f"{v:,.0f}" if v >= 10 else f"{v:.1f}" if v >= 1 else f"{v:.2g}"


def seconds(s: float) -> str:
    return f"{round(s, 1):g} s" if s < 60 else f"{round(s / 60, 1):g} min"


def rate(per_second: float) -> str:
    if per_second >= 1:
        return f"{num(per_second)} a second"
    return f"{per_second * 3600:,.0f} an hour" if per_second * 3600 >= 1 else "under 1 an hour"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# --- recommendations ------------------------------------------------------------------------------------------------------
def style(p: dict) -> tuple[str, str]:
    if p["latency"] == "interactive":
        return "Modular monolith", ("One service with clear modules. Answers are streamed. Split it when a second team joins or one part "
                                    "needs much more load.")
    return "Event-driven workers", "A queue in front, workers behind it, ports and adapters inside. A burst makes it slower, not broken."


def patterns(p: dict, topology: str) -> list[tuple[str, bool, str]]:
    """The twelve patterns, each with use it or not, and why."""
    caps, wait = set(p["capabilities"]), p["latency"] != "interactive"
    act, outside, many = bool(caps & ACTING), bool(caps - {"read"}), p["volume_per_day"] >= 1000
    apart = topology in LOOPS or many
    gate = any(m["kind"] == "human_gate" for m in decide(p)["mandatory"])
    backup = not wait or p["risk"] == "high"
    answers = (
        (True, f"The model{' and every outside system' if outside else ''} can fail. Stop calling it and use the way without AI"),
        (True, "3 tries with longer pauses" if wait else "One more try only, because a person waits"),
        (act, "A repeated call must change things only once" if act else "It changes nothing"),
        (wait, "Nobody waits for the answer, so work can stand in line and nothing is lost" if wait
         else "A person waits. Use a queue only for work after the answer"),
        ("payment" in caps, "Decision and payment are saved together" if "payment" in caps else "No payment or message that must not get lost"),
        (False, "Needed only when several systems change in one task"),
        (apart, "Parallel steps and heavy load need their own limits" if apart else "Load is low"),
        (many, "Equal work comes back at this volume" if many else "Too few requests to save money"),
        (backup, "Being down is expensive here" if backup else "The work can wait"),
        (gate, "Rules ask for it" if gate else "It does not act on its own"),
        (True, "Models and outside systems change more often than your rules"),
        (True, "Stop it in seconds, without a release"),
    )
    return [(name, on, why) for name, (on, why) in zip(PATTERNS, answers)]


def data_plan(p: dict) -> list[tuple[str, str]]:
    docs, private, many = p["knowledge"], p["data_sensitivity"] in PRIVATE, p["volume_per_day"] >= 1000
    return list(zip(RAG_TOPICS, (
        "Hybrid search (words and meaning), then reranking" if docs else "Not needed. Read the facts from the source system",
        "Postgres with pgvector. A separate product only above a few million pieces" if docs else "None",
        ("A self-hosted one, such as bge-m3" if private else "bge-m3, or the one of your cloud") if docs else "None",
        "bge-reranker, best 5 of 30" if docs else "None",
        "By heading, about 400 tokens, with source and date" if docs else "Nothing to cut",
        "Filter before the search, never after" if docs else "Rights of the person who asks",
        "Postgres: state, results and audit log",
        "Search results and equal answers. Never personal data" if many else "Nothing yet, the volume is low",
        "Only the current task")))


def technology(p: dict) -> list[tuple[str, str]]:
    wait, outside, regulated = p["latency"] != "interactive", bool(set(p["capabilities"]) - {"read"}), p["data_sensitivity"] == "regulated"
    return list(zip(TECH_TOPICS, (
        "LangGraph: saves state" + (" and pauses for approval" if outside else ""),
        "Python workers and a small API" if wait else "FastAPI, answers are streamed",
        "MCP server per outside system, reading and changing apart" if outside else "MCP server, read only",
        "Gateway inside your network, approved models only" if regulated else "LiteLLM gateway: limits, cost, backup model",
        "OpenID Connect. The agent has the person's rights, not more",
        "Amazon SQS with a dead-letter queue" if wait else "Postgres table, for work after the answer",
        "Containers in your own network, 2 zones" if regulated else "Managed containers that grow with the load",
        "OpenTelemetry, one trace per request with its cost",
        "Shadow mode, then 5%, then all" if p["risk"] == "high" else "5% of requests, then all")))


def risks(p: dict, topology: str) -> list[tuple[str, str]]:
    caps = set(p["capabilities"])
    rows = [("LLM01", True, "Text from outside can carry hidden instructions. Treat it as data, never as an order."),
            ("LLM02", p["data_sensitivity"] in PRIVATE, "Personal data can reach a model or an answer. Remove it before the call and check the answer."),
            ("LLM03", caps & {"exec", "network"}, "Tools and packages from others run in your system. Pin versions and keep a list of allowed ones."),
            ("LLM05", caps & ACTING, "Code must check every value a model gives before it is used."),
            ("LLM06", caps & ACTING, "The agent can change something real. Small rights, and a person for each risky step."),
            ("LLM08", p["knowledge"], "Search can show a document the person may not see. Filter by access rights first."),
            ("LLM09", True, "The model can be wrong and sound sure. Show the source, or say \"I do not know\"."),
            ("LLM10", p["volume_per_day"] >= 10_000 or topology in LOOPS,
             "Loops and load can run up the bill. Set a maximum for steps, tokens and money.")]
    return [(OWASP_LLM[code], text) for code, on, text in rows if on]


def questions(p: dict) -> list[str]:
    caps = set(p["capabilities"])
    rows = [(True, "How is success measured, and who measures it?"),
            ("payment" in caps, "Who approves a payment, up to which amount, and how fast?"),
            (caps & ACTING, "What can be undone, and what cannot?"),
            (p["data_sensitivity"] in PRIVATE, "In which region must the data stay, and how long may it be kept?"),
            (p["knowledge"], "Who owns the documents, and how often do they change?"),
            (p["latency"] == "interactive", "Does the full answer have to be there in 5 seconds, or only the first words?"),
            (p["risk"] == "high", "What does one wrong answer cost, and who answers for it?"),
            (not p["budget_usd_month"], "What may it cost per month?"),
            (True, "What happens in the first hour when the model is down?")]
    return [text for on, text in rows if on]


def rejected(decision: dict) -> list[tuple[str, str]]:
    """The other approaches, each with the reason in plain words."""
    out = []
    for a in from_decision(decision):
        ruled = a["rejected_because"].startswith("Ruled")
        out.append((TOPOLOGY[a["topology"]][0], ("Not allowed here. " if ruled else "Possible, but not the best fit. ")
                    + a["rejected_because"].split(": ", 1)[-1]))
    return out


def model_fit(p: dict, body: dict, pricing: dict, now: float) -> list[dict]:
    """What each model size would cost when the system uses as many tokens as this design."""
    out = []
    for model, label in SIZES:
        if model not in pricing["models"]:
            continue
        trial = copy.deepcopy(body)
        for c in trial["components"]:
            if c["kind"] == "model":
                c["model"] = model
        e = estimate(trial, pricing, now, p["volume_per_day"])
        out.append({"label": label, "per_request": e["per_request_usd"], "monthly": e["monthly_usd"],
                    "fits": not p["budget_usd_month"] or e["monthly_usd"] <= p["budget_usd_month"]})
    return out


def brief(p: dict, rows: list[dict], entry_for, pricing: dict, now: float) -> dict:
    """Everything the answer shows, as plain data. `rows` is the published index and `entry_for` returns one published design."""
    d = decide(p)
    volume, budget = p["volume_per_day"], p["budget_usd_month"]
    peak, limit = volume / 86400 * PEAK_FACTOR, budget / (volume * DAYS_PER_MONTH)
    near = nearest(p, rows)
    body = next((e["body"] for e in (entry_for(n["id"]) for n in near) if e), None)
    fit = model_fit(p, body, pricing, now) if body else []
    name, say = TOPOLOGY[d["topology"]]
    return {"topology": d["topology"], "name": name, "say": say, "budget": budget, "volume": volume,
            "max_per_request": limit if budget else None, "peak": rate(peak), "rejected": rejected(d), "style": style(p),
            "patterns": patterns(p, d["topology"]), "data": data_plan(p), "technology": technology(p),
            "load": [{"scale": k, "volume": volume * k, "peak": rate(peak * k), "max_per_request": limit / k if budget else None} for k in SCALES],
            "fit": fit, "fit_from": near[0]["title"] if fit else "",
            "controls": [(CONTROL[m["kind"]], RULES[m["rule"]]) for m in d["mandatory"]], "risks": risks(p, d["topology"]),
            "questions": questions(p), "nearest": [{**n, "approach": TOPOLOGY[n["topology"]][0]} for n in near if n.get("topology") in TOPOLOGY]}
