# Blueprints options guide

What every page and option in Blueprints does, what it costs and where it lives in the code. Numbers are from the code
and the live site on 2026-12-16.

## The one-line answer

Blueprints is a library of reference architectures for AI agents. Each design passes a linter, carries a monthly cost
estimate and is refreshed when the tools it relies on change. You can **find** the nearest ready-made design (fixed rules)
or have an agent **design one for your case**. Plain code picks the topology, prices the design and judges the result;
models only read, draft and review.

## The menu

| Entry | Address | Use it to |
|---|---|---|
| Ready designs | `/` | Browse the published designs and filter them |
| Design my agent | `/finder` | **Find a ready design**: answer a few questions and get the nearest designs and the controls you need (fixed rules) |
| | `/architect` | **Get a new design**: describe your system in words and have an agent design, price and check it |
| Compare | `/compare` | Put two designs side by side |
| Building blocks | `/patterns` | Read the common ways to build an agent and when to use each |

Two links on top of both "Design my agent" pages switch between them.

`/custom` (retired) redirects to `/architect`.

## Ready designs (`/`)

- **Filters:** *Use case* (customer support, developer documentation, financial services, software engineering),
  *Risk* (low, medium, high), *Topology* (orchestrator-workers, router, workflow). Button **Show designs**.
- **Each card shows:** a small diagram of the topology, the title, a one-line summary, the monthly cost estimate, whether
  it passes the linter, the topology and the risk.
- **Four designs today:** Code review agent with a maintainer gate, Payment dispute handling with human decisions,
  Documentation Q&A with cited answers, Customer support agent with approved refunds.

## A design page (`/b/<id>`)

Read it top to bottom: it is the whole answer for one design.

| Section | What it tells you |
|---|---|
| Why this topology | The rules that chose it, such as "interactive latency: only workflow or router" or "high risk: autonomous removed" |
| Mandatory controls | Controls the rules require, such as human_gate, input_filter, audit_log, retrieval |
| Flow, Diagram (Mermaid) | Steps with model size and token counts in and out |
| Components, Guardrails | What each part is, and what each guardrail protects |
| Failure modes, Threats (OWASP) | What can go wrong, which component, and what mitigates it |
| Eval plan, Observability | Metrics, method and threshold; what to trace and watch |
| Estimated cost | Dollars per request and per month at the stated volume, plus end-to-end latency, with a dated price table |
| Volume and Tokens sliders | Re-price the design at your own volume (needs JavaScript) |
| Runnable starter | A LangGraph skeleton pinned to a version, checked against Radar's API snapshot of that version |

Token counts per step are estimates approved by the owner, not measurements; latency uses assumed speeds.

## Design my agent: find a ready design (`/finder`)

- **Fields:** Latency (interactive, near real time, batch); Requests per day; Risk (low, medium, high); Data (public,
  internal, pii, regulated); Autonomy (suggest, act with approval, act autonomously); Budget (USD a month); Kinds of
  request; Capabilities (read, write, exec, network, payment); Shape of the task (open-ended, subtasks can run in
  parallel, needs a knowledge base, quality-critical). Button **Find a blueprint**.
- **Pre-fill the form:** type up to 1,000 characters about your system and a small local model fills the form for you to
  check. This is the only model step you control; the answer is not taken on trust.
- **What you get:** the topology and the reasons for it, the mandatory controls, and the nearest published designs.
  Short notes from a small local model may be added; the decision itself is fixed rules, never a model.
- **Limits:** 20 finds a minute and 10 pre-fills a minute per visitor.

## Building blocks (`/patterns`)

Each pattern (prompt chaining, routing, parallelization, orchestrator and workers, evaluator and optimizer, ...) has:
**when to use**, **when not to**, **failure modes** and a **cost profile** (for example 3.0x calls and 2.0x latency for
orchestrator and workers). Use it to explain why a topology was chosen.

## Compare (`/compare`)

Pick a **First** and a **Second** design and press **Compare**: controls, failure modes and cost side by side.

## Design my agent: get a new design (`/architect`)

- **Input:** "What should the system do?" up to 2,000 characters, or one of the **Try** examples (Support agent with
  refunds, Contract review, Research digest). Button **Design it**. The page says plainly not to include confidential
  details: the description goes to model providers set not to keep or train on it, and the site owner can read runs for 7 days.
- **What the agent does (steps shown live):** Clarify, Must-haves, Decide, Ground, Draft the design, Capacity, Decision
  record, Check, Fix, Red team and review, Finish.
  1. *Clarify:* asks only the questions that change the design. Suggested answers are pre-selected. You can
     **Use these answers** or **Skip, use your assumptions**.
  2. *Must-haves:* lists up to 12 things your description requires; a must-have the design cannot show is listed as not shown.
  3. *Decide:* fixed rules pick the topology and the mandatory controls.
  4. *Ground:* picks the nearest published designs as a starting point.
  5. *Draft:* a model drafts one design. *Capacity:* code prices it at 1x, 10x and 100x load.
  6. *Decision record and runbook* are written. *Check / Fix:* the 24-rule linter and consistency checks must come back
     clean; a model repairs problems, up to 4 rounds.
  7. *Red team and review:* an independent review that also attacks the design and must score every area production-ready,
     up to 3 rounds. *Finish:* the verdict and the price.
- **Result page:** tabs **Design**, **Decision record**, **Capacity**, **Runbook**, **Review**, **Trace**; a cost
  line (dollars a month and per request) and what the design cost to make; a cheaper option if the budget is tighter;
  **Download Markdown** and **Download JSON**; **Refine this design** (one instruction up to 300 characters, starts a new
  run); **Start a new design**. The link is private and can be revisited.
- **Outcomes:** *passed*, or *not ready* when the rounds ran out or a step failed; the page says which.
- **Limits:** about 8 to 12 minutes a design, 3 designs a day per visitor; everything is deleted after 7 days. On the live
  site a run is capped at $0.20 and the whole site at $0.25 a day, and the owner can switch new designs off (the page then
  says it is not taking new designs).

**Live since 2026-12-24 (2026-12-24):** a box "Show me the draft before the final review" (approve, up to two changes, or
stop; the draft waits 30 minutes), designs that continue after a server restart, a "Try a sample" row on `/finder`,
`/architect` and `/compare`, and a "See a finished example" link when the owner has marked a run.

## Answers I can give safely

- "Who picks the architecture?" Fixed rules (`blueprints/decision.py`) pick the topology and mandatory controls from your
  requirements. A model only drafts the detail and reviews it.
- "How do you know a design is valid?" It must pass a 24-rule linter plus consistency checks, and an independent review.
- "How is cost computed?" By code from a dated price table and per-step token estimates, not by a model. Estimates are
  labelled as estimates.
- "What if the model fails?" The run ends as *not ready* and says why; it does not publish a guess.
- "What is Find a ready design versus Get a new design?" Find is fixed rules over a library (instant, no agent). Get a new design is an
  agent that produces a new design and checks it (minutes, capped cost).

## Do not claim

- That the cost figures are measurements: tokens per step are estimates and prices carry a date.
- That Get a new design is private: the owner can read runs for 7 days.
- That Get a new design is always available: it can be switched off or run into the daily spend cap.

## Try it

Example finder inputs and a new-design example are in `test-data/` next to this file (start with `test-data/README.md`).
