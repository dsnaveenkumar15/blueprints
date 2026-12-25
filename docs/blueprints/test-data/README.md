# Blueprints test inputs

Open https://blueprints.naveenlabs.tech and choose "Design my agent". Both ways there have the same text box and the same
four samples ("Try a sample"). They live in `blueprints/samples.py`; `tests/test_blueprints_samples.py` checks the promises below.

## Find a ready design (`/finder`, free, about one second, fixed rules only)

Press a sample, then "Get the answer".

| Sample | You should get |
|---|---|
| Support agent with refunds | **Router**. Four required controls: a person approves, input filter, audit log, document search. |
| Contract review | **Writer and checker** (a second model checks the first). One required control: document search. |
| Research digest | **Lead and workers**. Two required controls: sandbox and rate limit. |
| Pharmacy support | **Router**. Four required controls: a person approves, input filter, audit log, output filter. |

Open "Options rejected, and why" to explain every choice. "Fill the fields from my text" uses a small local model; when it is
busy the page says so and the fields can be filled by hand.

## Get a new design (`/architect`, a model drafts it, costs real money, so run it sparingly)

The long text of "Pharmacy support" is also in `design-mine-example.txt`. A run takes about 8 to 12 minutes and costs a few cents.
Limits: 3 designs a day for each visitor and $0.20 for each run, unless the owner changed them in the console. The result is
deleted after 7 days. A run ends with a design in every case: passed, complete with open points, or a starting point from the rules.

## Other pages with nothing to type

- `/` library: filter by use case, risk and topology; open any of the 4 designs.
- `/compare`: opens with three designs; tick two to four, click a topic for its details.
- `/patterns`: the pattern catalogue.
