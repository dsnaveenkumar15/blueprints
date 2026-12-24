"""Ready inputs the pages offer, so a demo needs nothing but the page. Each says what to expect: exact where fixed rules
decide (tests/test_blueprints_samples.py checks it), what to look at where a model does."""

FINDER = [
    {"label": "Support assistant",
     "text": "A customer support assistant that answers questions from our help centre and escalates to a human when unsure.",
     "profile": {"latency": "interactive", "volume_per_day": 20000, "risk": "medium", "data_sensitivity": "internal",
                 "autonomy": "suggest", "budget_usd_month": 2000, "capabilities": ["read"], "open_ended": False, "task_kinds": 3,
                 "parallelizable": False, "knowledge": True, "quality_critical": False},
     "expect": "Several kinds of question that need documents. Expect the router topology and two required controls: retrieval and "
               "rate_limit.", "topology": "router", "controls": ["retrieval", "rate_limit"]},
    {"label": "Refund agent",
     "text": "An agent that reviews refund requests, checks the order system and issues refunds up to a limit.",
     "profile": {"latency": "near_real_time", "volume_per_day": 5000, "risk": "high", "data_sensitivity": "pii",
                 "autonomy": "act_with_approval", "budget_usd_month": 5000, "capabilities": ["read", "write", "payment"],
                 "open_ended": False, "task_kinds": 4, "parallelizable": False, "knowledge": False, "quality_critical": True},
     "expect": "It moves money and sees personal data. Expect the router topology and three required controls: human_gate, "
               "input_filter and audit_log. In the reasons, look for the rule that rules out an autonomous agent.",
     "topology": "router", "controls": ["human_gate", "input_filter", "audit_log"]},
    {"label": "Nightly report",
     "text": "A nightly job that reads sales files and writes a summary report.",
     "profile": {"latency": "batch", "volume_per_day": 200, "risk": "low", "data_sensitivity": "internal", "autonomy": "suggest",
                 "budget_usd_month": 200, "capabilities": ["read"], "open_ended": False, "task_kinds": 1, "parallelizable": False,
                 "knowledge": False, "quality_critical": False},
     "expect": "Simple, low-risk work. Expect the workflow topology and no required controls: the rules do not add what the "
               "job does not need.", "topology": "workflow", "controls": []},
]

DESIGN = [
    {"label": "Support agent with refunds",
     "text": "A support agent for an online shop that answers order questions from our help articles and can issue refunds up to $200.",
     "expect": "Look at how the design controls refunds, and whether the $200 limit appears in it."},
    {"label": "Contract review",
     "text": "Reviews supplier contracts for a legal team, flags risky clauses and suggests edits. Lawyers make every final decision.",
     "expect": "Look at whether the lawyers keep the final decision, and what happens when the agent misses a clause."},
    {"label": "Research digest",
     "text": "Every night, reads new papers and blog posts on a topic and writes a short digest with links for an engineering team.",
     "expect": "Look at the latency target: nobody waits for a nightly job, so slower and cheaper steps are fine."},
    {"label": "Pharmacy support (long)",
     "text": "We run a mid-size online pharmacy. We want an assistant for our support team (about 30 agents) that reads an incoming "
             "customer email, looks up the order and the prescription status in our order system, drafts a reply, and proposes a "
             "refund or a re-ship when the order was damaged or late. A support agent must approve every refund and every re-ship "
             "before anything is sent or paid. Customer data includes names, addresses and prescription details, so it counts as "
             "sensitive personal data and must not leave our region. About 3,000 emails a day, replies within a few minutes are "
             "fine. We want an audit trail of every decision, and the assistant must never give medical advice: anything about "
             "dosage or side effects goes straight to a pharmacist. Monthly budget for the model is about 3,000 USD.",
     "expect": "Many firm rules in one text. Look at the must-haves step in the log, then find the approval of refunds, the audit "
               "trail, the region rule and the pharmacist in the design."},
]

COMPARE = [
    {"label": "Support agent and document Q&A", "a": "support-agent", "b": "docs-rag", "differs": ["Topology", "Risk", "Components"],
     "expect": "One can refund orders, the other only answers from documents. Look at topology, risk and components."},
    {"label": "Support agent and payment disputes", "a": "support-agent", "b": "dispute-handling", "differs": ["Data", "Guardrails", "Latency"],
     "expect": "Both keep a person in charge of money and have the same topology. Look at data, guardrails and latency."},
]
