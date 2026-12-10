# gatework

Open-source SDK that checks an AI agent's reply and actions against the company's records before they go out.
`gatework` is a placeholder name (see `docs/open-questions.md`).
The engine decides; the SDK acts on its decision.

## Use

Quickstart (`examples/quickstart.py`; scripted engine by default):

```sh
python examples/quickstart.py                                         # scripted engine
GATEWORK_ENGINE=grpc://127.0.0.1:7400 python examples/quickstart.py   # running engine
```

```python
from gatework import Workflow, action, lookup
from gatework.evidence import Engine

engine = Engine(url="grpc://127.0.0.1:7400", tenant="demo")   # or refund_bot.make_engine("US")
wf = Workflow("refund-bot", engine=engine, rule_book="refund",
              tools=[lookup(get_order), action(issue_refund)])
result = wf.run(refund_agent, "Customer asks for a refund on order ORD-10236",
                context={"order_id": "ORD-10236", "customer_id": "CUS-0003"})
```

One case per `run()`:

1. The engine builds a fact sheet: numbered facts (`F1`, `F2`, ...), missing items, rules that apply.
2. Sheet not sufficient: a person takes the case; the agent does not run (watch mode does not override Step 2).
3. The agent gets `request.sheet` (`rendered`, `facts`), `request.reasons`, `request.tools`; `request.messages()` gives both as chat messages.
4. Lookups run and are recorded. Actions are held; the agent gets `{"status": "held", "action_id", "tool", "args", "note": "runs only after the check passes"}` and carries on.
5. The engine checks reply, lookups, held actions and strict-mode claims in one call.
6. `send`: held actions run once, reply returned. `retry`: agent reruns with the engine's reasons. `block`: queued, never retried. `person`: queued. Watch mode: post-sheet failures still send, with `would_outcome` set.
7. Engine down or erroring at any step: held actions never run; a person takes the case.

Strict mode: return `Reply(text, claims=(claim(request.sheet, "F1"),))`; the engine checks each claim against its fact.

Record: one JSON line per case in a `Trace` file; `replay_file(path, engine)` re-checks it and reports differences.
Queue: `EscalationQueue` holds blocked and person cases, plus `watch` items (watch mode sent the case; the engine would have stopped it).
`queue.resolve(case, "overrule", by="ana")` records a false alarm; `queue.counts()` gives flags, watch flags, false alarms and the false-alarm rate.
`queue.review(case, "miss", by="ana", found="sample")` records a person's verdict on a sent case (`found="complaint"` for one traced back from a complaint).
Metrics: `python -m gatework.metrics --trace cases.jsonl [--queue escalations.jsonl] [--review-sample 0.05]` rolls up unchecked share, time added, would-block money, false-alarm rate, miss rate, and joins the latest approver per case from the queue.
Miss rate = sampled sent cases marked miss / sampled sent cases reviewed; complaint misses are counted apart.

Tool-calling agents:
- OpenAI-style loop: answer each tool call with `tools.run_tool_call(name, arguments)` (JSON text back).
- LangGraph: `ToolCallNode()` in place of `ToolNode`; `agent_from_runnable(graph, messages_key="messages")` seeds the chat.
- Neither adapter imports its framework.
- A failing tool call sends the case to a person.

Examples (all run on the scripted engine; all tested):
- `examples/quickstart.py`: US and EU cases; `GATEWORK_ENGINE` switches to a running engine.
- `examples/refund_bot.py`: retry on a wrong amount, then send.
- `examples/refund_bot_integrations.py`: plain function and LangGraph node.
- `examples/tool_calls.py`: OpenAI-style tool loop with a held refund.
- `examples/strict_answer.py`: strict-mode claims.

`InMemoryEngine` is a scripted stub: tests queue the sheets and results a real engine would return.

## Develop

```sh
make setup   # venv + dev dependencies
make check   # proto drift, lint, types, tests
```

Test tiers, skips and rules: `TESTING.md`.

The protobuf contract lives in `proto/`; `api_version` "2" since 2026-12-07: `BuildFactSheet` and `CheckCase` only (ADR 017).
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
