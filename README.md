# gatework

Open-source SDK that wires a context engine and deterministic gates into AI agents.
`gatework` is a placeholder name (see `docs/open-questions.md`).

## Use

```python
from gatework import Workflow, rule, Block
from gatework.evidence import Engine

engine = Engine(url="grpc://127.0.0.1:7400", tenant="demo")   # a running Gatework engine
wf = Workflow("refund-bot", engine=engine)
wf.step("lookup", sufficiency="refund-rubric")                 # engine checks evidence before the model acts
```

`examples/quickstart.py` runs the full flow against the engine from the `adapters-rubrics` quickstart.
Without a running engine, `InMemoryEngine` runs the same workflows for tests, and `InProcessEngine` (compiled `gatework-engine` wheel, licensed separately) runs the real verdict logic locally.
See `examples/` for the refund bot with the plain-function and LangGraph adapters.

## Develop

```sh
make setup   # venv + dev dependencies
make check   # proto drift, lint, types, tests
```

The protobuf contract lives in `proto/`.
Private repos (`engine`, `adapters-rubrics`) implement it.
This repo never depends on them.

## Docs

- `docs/decisions/`: why we chose what we chose, with alternatives
- `docs/attempts.md`: what failed, why, and how it was fixed
- `docs/open-questions.md`: questions we defaulted on and should revisit

## License

Apache License 2.0.
See `LICENSE`.
The engine and rubric repos are separate and proprietary.

Evidence traces include copied evidence values so later database mutations cannot change the recorded decision inputs.
Trace files therefore contain source data; apply the application's data-access and retention policy.
Cross-domain workflow acceptance runs with `make generality-check` in the sibling `adapters-rubrics` repository.
