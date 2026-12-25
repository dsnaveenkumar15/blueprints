# Blueprints test inputs

Open https://blueprints.naveenlabs.tech. Results below are what the live site gave on 2026-12-16.

The same inputs are buttons in the pages ("Try a sample"; built and deployed 2026-12-24). They live in
`blueprints/samples.py`, and `tests/test_blueprints_samples.py` checks that they match this guide.

## Find a ready design (free; fixed rules choose the topology, a small local model only writes the notes)

Open `/finder`, fill the form with these values and press "Find a blueprint". The description box is optional; "Pre-fill the form" uses the small local model to fill the other fields from it.

| Scenario | Fill in | You should get |
|---|---|---|
| Support assistant | Text: "A customer support assistant that answers questions from our help centre and escalates to a human when unsure." Latency interactive, 20000 requests a day, risk medium, data internal, autonomy suggest, budget 2000, 3 kinds of request, capability read, tick "needs a knowledge base". | Topology **router**. Mandatory controls: retrieval, rate_limit. Nearest: Documentation Q&A with cited answers (distance 2), Customer support agent with approved refunds, Code review agent with a maintainer gate. |
| Refund agent | Text: "An agent that reviews refund requests, checks the order system and issues refunds up to a limit." Latency near real time, 5000 a day, risk high, data pii, autonomy act with approval, budget 5000, 4 kinds, capabilities read + write + payment, tick "quality-critical". | Topology **router**. Mandatory controls: human_gate, input_filter, audit_log. Nearest: Payment dispute handling with human decisions (2.4), Customer support agent with approved refunds. The reasons list says autonomous topologies were removed because risk is high. |
| Nightly report | Text: "A nightly job that reads sales files and writes a summary report." Latency batch, 200 a day, risk low, data internal, autonomy suggest, budget 200, 1 kind, capability read. | Topology **workflow**. No mandatory controls. Nearest: Documentation Q&A with cited answers (4). |

Read the "Why" lines: each is a rule that fired, so you can explain every choice. The topology, controls and nearest designs come from fixed rules (no model). Only "Adaptation notes" come from the small model and are labelled "Written by a small local model; check it against the rules above". They can be wrong: on the nightly report the notes mentioned customer support and refunds, which the input never said. That is a good example of why the label is there.

## Get a new design (a model drafts a design; costs real money, so run it sparingly)

Open `/architect`, paste the text in `design-mine-example.txt` (under 2,000 characters), and start. It takes 8 to 12 minutes. Limits: 3 designs a day per visitor, $0.20 per run. The result is deleted after 7 days. I did not run this example. Expected end state: a design that passes the 24-rule linter, with a coverage check against the must-haves it listed.

## Other pages with nothing to type

- `/` library: filter by use case, risk and topology; open any of the 4 designs.
- `/compare`: put two designs side by side.
- `/patterns`: the pattern catalogue.
