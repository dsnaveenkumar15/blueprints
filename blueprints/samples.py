"""Ready inputs for "Design my agent", so a demo needs nothing but the page. Both ways use the same four: `profile` fills the
fields, `instant` says what the fixed rules answer (tests/test_blueprints_samples.py checks it) and `expect` what to look at in
a design from the AI agent."""

SAMPLES = [
    {"label": "Support agent with refunds",
     "text": "A support agent for an online shop that answers order questions from our help articles and can issue refunds up to $200.",
     "expect": "Look at how the design controls refunds, and whether the $200 limit appears in it.",
     "instant": "Money and personal data. Expect a router with four required controls, and a person who approves refunds.",
     "profile": {"latency": "interactive", "volume_per_day": 2000, "risk": "high", "data_sensitivity": "pii",
                 "autonomy": "act_with_approval", "budget_usd_month": 1500, "capabilities": ["read", "write", "payment"], "open_ended": False,
                 "task_kinds": 3, "parallelizable": False, "knowledge": True, "quality_critical": False},
     "topology": "router", "controls": ["human_gate", "input_filter", "audit_log", "retrieval"]},
    {"label": "Contract review",
     "text": "Reviews supplier contracts for a legal team, flags risky clauses and suggests edits. Lawyers make every final decision.",
     "expect": "Look at whether the lawyers keep the final decision, and what happens when the agent misses a clause.",
     "instant": "Quality matters most. Expect a second model that checks the first one, and one required control.",
     "profile": {"latency": "near_real_time", "volume_per_day": 100, "risk": "high", "data_sensitivity": "internal",
                 "autonomy": "suggest", "budget_usd_month": 500, "capabilities": ["read"], "open_ended": False,
                 "task_kinds": 1, "parallelizable": False, "knowledge": True, "quality_critical": True},
     "topology": "evaluator-optimizer", "controls": ["retrieval"]},
    {"label": "Research digest",
     "text": "Every night, reads new papers and blog posts on a topic and writes a short digest with links for an engineering team.",
     "expect": "Look at the latency target: nobody waits for a nightly job, so slower and cheaper steps are fine.",
     "instant": "Open work that splits up. Expect a lead model that plans for parallel workers, and two required controls.",
     "profile": {"latency": "batch", "volume_per_day": 1, "risk": "low", "data_sensitivity": "public",
                 "autonomy": "suggest", "budget_usd_month": 50, "capabilities": ["read", "network"], "open_ended": True,
                 "task_kinds": 1, "parallelizable": True, "knowledge": False, "quality_critical": False},
     "topology": "orchestrator-workers", "controls": ["sandbox", "rate_limit"]},
    {"label": "Pharmacy support",
     "text": "We run a mid-size online pharmacy. We want an assistant for our support team (about 30 agents) that reads an incoming "
             "customer email, looks up the order and the prescription status in our order system, drafts a reply, and proposes a "
             "refund or a re-ship when the order was damaged or late. A support agent must approve every refund and every re-ship "
             "before anything is sent or paid. Customer data includes names, addresses and prescription details, so it counts as "
             "sensitive personal data and must not leave our region. About 3,000 emails a day, replies within a few minutes are "
             "fine. We want an audit trail of every decision, and the assistant must never give medical advice: anything about "
             "dosage or side effects goes straight to a pharmacist. Monthly budget for the model is about 3,000 USD.",
     "expect": "Many firm rules in one text. Look at the must-haves step in the log, then find the approval of refunds, the audit "
               "trail, the region rule and the pharmacist in the design.",
     "instant": "Regulated data and money. Expect a router with four required controls, the last one checks every answer.",
     "profile": {"latency": "near_real_time", "volume_per_day": 3000, "risk": "high", "data_sensitivity": "regulated",
                 "autonomy": "act_with_approval", "budget_usd_month": 3000, "capabilities": ["read", "write", "payment"], "open_ended": False,
                 "task_kinds": 3, "parallelizable": False, "knowledge": False, "quality_critical": True},
     "topology": "router", "controls": ["human_gate", "input_filter", "audit_log", "output_filter"]},
]
