# gatework

Open-source SDK that wires a context engine and deterministic gates into AI agents.
`gatework` is a placeholder name (see `docs/open-questions.md`).

## Develop

```sh
make setup   # venv + dev dependencies
make check   # proto drift, lint, types, tests
```

The protobuf contract lives in `proto/`. Private repos (`engine`, `adapters-rubrics`) implement it.
This repo never depends on them.

## Docs

- `docs/decisions/`: why we chose what we chose, with alternatives
- `docs/attempts.md`: what failed, why, and how it was fixed
- `docs/open-questions.md`: questions we defaulted on and should revisit

## License

Apache License 2.0. See `LICENSE`. The engine and rubric repos are separate and proprietary.
