# Blueprints options guide

What every page and option in Blueprints does, what it costs and where it lives in the code. Numbers are from the code
and the live site on 2026-12-25.

## The one-line answer

Blueprints is a library of reference architectures for AI agents. Each design passes a linter, carries a monthly cost
estimate and is refreshed when the tools it relies on change. You can **find** the nearest ready-made design (fixed rules)
or have an agent **design one for your case**. Plain code picks the topology, prices the design and judges the result;
models only read, draft and review.

## The menu

| Entry | Address | Use it to |
|---|---|---|
| Ready designs | `/` | Browse the published designs and filter them |
| Design my agent | `/finder` | **Find a ready design**: fill a few fields and get the approach, limits, controls and nearest designs in a second (fixed rules) |
| | `/architect` | **Get a new design**: describe your system in words and have an agent design, price and check it |
| Compare | `/compare` | Put two to four designs side by side in 13 topics |
| Building blocks | `/patterns` | Read the common ways to build an agent and when to use each |

A switch at the top changes between the two ways. The page, the text box and the samples are the same, and the text goes along.

`/custom` (retired) redirects to `/architect`.

## Ready designs (`/`)

- **Filters:** *Use case* (customer support, developer documentation, financial services, software engineering),
  *Risk* (low, medium, high), *Topology* (orchestrator-workers, router, workflow). Button **Show designs**.
- **Each card shows:** a small diagram of the topology, the title, a one-line summary, the monthly cost estimate, whether
  it passes the linter, the topology and the risk.
- **Four designs today:** Code review agent with a maintainer gate, Payment dispute handling with human decisions,
  Documentation Q&A with cited answers, Customer support agent with approved refunds.

## A design page (`/b/<id>`)

The diagram, its steps and four numbers come first (cost, response time, load, who decides), with **Met**, **Tight** (over 80%
of the limit used) or **Missed** against the design's own target. The rest opens on click; **Open all** opens everything.

| Part | Topics |
|---|---|
| What and why | Business goal; why this architecture, with the options rejected; main decisions with their reasons |
| How it is built | Design patterns (12, used or not, and why); RAG and data; technology; parts and controls |
| How it runs | Load at 1x, 10x and 100x, cost of each step and sliders; security (OWASP) with the worst case; governance; failures and recovery; tests and monitoring |
| How it goes live | Rollout steps and the way back; effort, people, lock-in and open risks |
| Code and records | Runnable LangGraph starter; every rule that fired; tools with their live grade; versions; Mermaid source |

Token counts per step are estimates approved by the owner, not measurements; the response time uses assumed speeds. Effort,
people and recovery times are assumptions and say so.

## Design my agent: find a ready design (`/finder`)

- **Fields:** response time, requests a day, budget, kinds of request, risk, data, what the agent may do, what it needs to do
  (read, change data, run code, internet, money) and the shape of the task. Button **Get the answer**.
- **Samples:** four, the same as for the AI agent. A sample fills the text and every field.
- **Fill the fields from my text:** a small local model reads up to 2,000 characters and fills the fields for you to check.
- **What you get, in about a second and from fixed rules only:** the approach, the highest cost per request that keeps the
  budget, load at the busiest hour, required controls, options rejected, patterns, RAG and data, technology, which model size
  fits, main risks, questions to settle first and the nearest ready designs.
- **Limits:** 20 answers a minute and 10 pre-fills a minute per visitor.

## Building blocks (`/patterns`)

Each pattern (prompt chaining, routing, parallelization, orchestrator and workers, evaluator and optimizer, ...) has:
**when to use**, **when not to**, **failure modes** and a **cost profile** (for example 3.0x calls and 2.0x latency for
orchestrator and workers). Use it to explain why a topology was chosen.

## Compare (`/compare`)

Opens with three designs. Tick two to four, click a topic for its details, or show **Only differences**. The address keeps the
choice, so a comparison can be shared. There is no total score, because the designs solve different problems.

## Design my agent: get a new design (`/architect`)

- **Input:** "What should the system do?" up to 2,000 characters, or one of the four samples. Button **Design it**. The page says plainly not to include confidential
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
- **Result page:** the same page as a ready design, plus **Checked by a second AI**: scores in 8 areas, attacks tried, a cheaper
  version, what the agent assumed and every step it took. **Download the design** (Markdown) or JSON, and **Change this design**
  (one instruction up to 300 characters, starts a new run). The link is private and can be revisited.
- **Outcomes:** *Passed the review*; *Complete design, n open points* with each point and its fix; *Not reviewed*; or *Starting
  point from fixed rules* when no model could draft. There is a design to download in each case.
- **Limits:** about 8 to 12 minutes a design, 3 designs a day per visitor; everything is deleted after 7 days. On the live
  site a run is capped at $0.20 and the whole site at $0.25 a day, and the owner can switch new designs off (the page then
  says it is not taking new designs).

**Live since 2026-12-24:** a box "Show me the draft before the final review" (approve, up to two changes, or
stop; the draft waits 30 minutes), designs that continue after a server restart, and a "See a finished example" link when the
owner has marked a run.

## Answers I can give safely

- "Who picks the architecture?" Fixed rules (`blueprints/decision.py`) pick the topology and mandatory controls from your
  requirements. A model only drafts the detail and reviews it.
- "How do you know a design is valid?" It must pass a 24-rule linter plus consistency checks, and an independent review.
- "How is cost computed?" By code from a dated price table and per-step token estimates, not by a model. Estimates are
  labelled as estimates.
- "What if the model fails?" The call is tried again, then a backup model is used. If no model works, code makes a starting
  point from the nearest ready design and says so.
- "What is Find a ready design versus Get a new design?" Find is fixed rules over a library (instant, no agent). Get a new design is an
  agent that produces a new design and checks it (minutes, capped cost).

## Do not claim

- That the cost figures are measurements: tokens per step are estimates and prices carry a date.
- That Get a new design is private: the owner can read runs for 7 days.
- That Get a new design is always available: it can be switched off or run into the daily spend cap.

## Try it

Example finder inputs and a new-design example are in `test-data/` next to this file (start with `test-data/README.md`).
