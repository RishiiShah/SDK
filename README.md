# gatework

Open-source SDK that gives AI agents proper context first, then checks deterministically whether their answers used it.
`gatework` is a placeholder name (see `docs/open-questions.md`).

## Use

```python
from gatework import Workflow
from gatework.evidence import Engine

engine = Engine(url="grpc://127.0.0.1:7400", tenant="demo")   # a running Gatework engine
wf = Workflow("support", engine=engine)
wf.step("answer", output=Reply, sufficiency="order-rubric", cite="answer")
```

The engine fetches the records the rubric names and checks they are sufficient before the model acts.
The agent receives them as a numbered `bundle` (`bundle.render()` gives prompt text) and writes its reply with placeholders such as `{E1.total}`.
The SDK fills in the real values and rejects any number, amount, date or ID the agent typed itself; the agent retries with the reason, then the step escalates.
Facts written without digits are not detected (ADR 013).
`examples/cited_answer.py` shows the whole loop.

`examples/quickstart.py` runs the full flow against the engine from the `adapters-rubrics` quickstart.
Without a running engine, `InMemoryEngine` runs the same workflows for tests, and `InProcessEngine` (compiled `gatework-engine` wheel, licensed separately) runs the real verdict logic locally.
See `examples/` for the refund bot with the plain-function and LangGraph adapters.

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

## Traces

Evidence traces include copied evidence values so later database mutations cannot change the recorded decision inputs.
Trace files therefore contain source data; apply the application's data-access and retention policy.

## Docs

- `docs/decisions/`: why we chose what we chose, with alternatives
- `docs/attempts.md`: what failed, why, and how it was fixed
- `docs/open-questions.md`: questions we defaulted on and should revisit

## License

Apache License 2.0.
See `LICENSE`.
The engine and rubric repos are separate and proprietary.
