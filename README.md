# gatework

Open-source SDK that checks an AI agent's reply and actions against the company's records before they go out.
`gatework` is a placeholder name (see `docs/open-questions.md`).
The engine decides; the SDK acts on its decision.

## Use

```python
from gatework import Workflow, action, lookup
from gatework.evidence import Engine

engine = Engine(url="grpc://127.0.0.1:7400")   # a running Gatework engine
wf = Workflow("refunds", engine=engine, rule_book="refund",
              tools=[lookup(get_order), action(issue_refund)])
result = wf.run(my_agent, "Refund order 8812", context={"order_id": "8812"})
```

One case per `run()`:

1. The engine builds a fact sheet: numbered facts (`F1`, `F2`, ...), missing items, rules that apply.
2. Sheet not sufficient: a person takes the case; the agent does not run (watch mode: it runs, the record keeps `would_outcome`).
3. The agent gets `request.sheet`, `request.reasons` and `request.tools`.
4. Lookups run and are recorded. Actions are held; the agent gets "held until checked".
5. The engine checks reply, lookups, held actions and strict-mode claims in one call.
6. `send`: held actions run once, reply returned. `retry`: agent reruns with the engine's reasons. `block`: queued, never retried. `person`: queued.
7. Engine down or erroring at any step: held actions never run; a person takes the case.

Strict mode: return `Reply(text, claims=(claim(request.sheet, "F1"),))`; the engine checks each claim against its fact.

Record: one JSON line per case in a `Trace` file; `replay_file(path, engine)` re-checks it and reports differences.
Queue: `EscalationQueue` holds blocked and person cases; `queue.resolve(case, "overrule", by="ana")` records a false alarm.

Examples: `examples/refund_bot.py` (scripted engine), `examples/refund_bot_integrations.py` (plain function and LangGraph), `examples/strict_answer.py`, `examples/quickstart.py` (running engine).
`InMemoryEngine` is a scripted stub: tests queue the sheets and results a real engine would return.
`InProcessEngine` still serves only the old rubric calls; it goes in phase 4.

## Develop

```sh
make setup   # venv + dev dependencies
make check   # proto drift, lint, types, tests
```

Test tiers, skips and rules: `TESTING.md`.
Cross-domain workflow acceptance runs with `make generality-check` in the sibling `adapters-rubrics` repository.

The protobuf contract lives in `proto/`.
Private repos (`engine`, `adapters-rubrics`) implement it.
This repo never depends on them.

## Records

Case records hold the request, the fact sheet values, lookup results and the reply, so later database changes cannot change the recorded inputs.
Record and queue files therefore contain source data; apply the application's data-access and retention policy.

## Docs

- `docs/decisions/`: why we chose what we chose, with alternatives
- `docs/attempts.md`: what failed, why, and how it was fixed
- `docs/open-questions.md`: questions we defaulted on and should revisit

## License

Apache License 2.0.
See `LICENSE`.
The engine and rubric repos are separate and proprietary.
