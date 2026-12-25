# Blueprints: what was built, and when

Blueprints' completed work, in order. How it works: [`ARCHITECTURE.md`](ARCHITECTURE.md). Commit messages have the
detail.

## Where things stand (2026-12-25)

- Live at `blueprints.naveenlabs.tech`: ready designs, instant answer, AI design agent, compare, building blocks, runnable
  starters, lint API.
- Nightly generation is **paused** (2026-10-11): 3 generated drafts wait unreviewed in `/admin`; the Architect's caps are
  $0.20 per design and $0.25 per day.
- About 720 tests; library evaluation at 1.00.

## Timeline

| Date | Work |
|---|---|
| 2026-09-30 | Designed: linted, priced reference architectures where code decides and a model only drafts |
| 2026-10-01 | Engine: schema, decision engine, linter, cost model, diagrams, owner approval, living links to tool grades and package data, generation with lint-driven revisions, 4 seeds and 16 briefs. Site: gallery, blueprint pages with cost sliders, patterns, Finder, lint API, admin draft preview |
| 2026-10-02 | v1.1: compare, runnable LangGraph starters checked against published API data, bring-your-own-key custom blueprints. Hardening sweep (linter warnings, NaN bodies, rate limits before validation). Became its own repository |
| 2026-10-03 | Deployed; product design with light and dark themes; hardened container and headers |
| 2026-10-07 | "Design canvas" identity: gallery home with filters in the hero, topology thumbnails, flow canvas on each blueprint. Architect agent: clarify, ground, draft, record and runbook, check-and-fix loop, one paid review that also red-teams; launch gate 8/8; switched on. Salted visitor keys; compact question cards |
| 2026-10-08 | Owner controls (Architect switch and limits, batch cap, weekly brake, stop-all) and the private control interface; generation moved to OpenRouter with a daily cap; rate-limited calls retry in minutes |
| 2026-10-09 | Own architecture and history documents |
| 2026-10-11 | Nightly generation paused from the owner's console until the waiting drafts are reviewed; the private report lists recent runs and batch jobs (metadata only) for the console |
| 2026-11-12 | Engineering explainer deck (`docs/blueprints/explainer.html`): 18 slides in Blueprints' own look, with a 3D design canvas of a real Architect design, the system, a decision matrix of five real profiles against the six topologies, the Architect graph and the trust boundaries (the visitor's own key never reaches the server); the cost model, review and red team worked from that design. Every number checked against the code, the published library and the launch-gate record. The architecture diagram now shows web reading Trust and Radar data for lint context |
| 2026-12-16 | Explainer deck: a "Try it" slide (slide 3) with the three finder scenarios and the Design mine example; deck is now 22 slides. |
| 2026-12-24 | Built and deployed: Architect checkpoints (a design cut off by a restart continues from its last finished step, at most twice), an optional approval step before the final review (approve, up to two changes, or stop), ready samples in the Finder, Architect and Compare pages, and a link to a finished example when the owner has marked one |
| 2026-12-25 | Menu in plain words, same look: Ready designs, Design my agent (joins "Find a design" and "Design mine", with two links on top to switch), Compare, Building blocks (was Patterns). Addresses unchanged. |
| 2026-12-25 | Architect level: one page shape for ready and new designs (diagram, four numbers, 14 topics), Compare in 13 topics for two to four designs, one "Design my agent" page for both ways, an instant answer from rules only. The AI agent always ends with a usable design: budget checked in code, best version kept, retry, backup model, starting point from rules. Prices checked and dated 2026-12-25. Pages compressed and versioned files cached |

## Open items

- Review the 3 generated drafts in `/admin` (publish the good ones), then decide whether to resume nightly generation.
- Pattern catalogue entries stay drafts until marked `reviewed`.
- The explainer deck still shows the pages as they were on 2026-12-16.
- Deferred minors: a volume of 0 shows "$0/mo"; loose spacing on the questions page.
