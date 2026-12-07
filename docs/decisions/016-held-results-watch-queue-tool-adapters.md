# 016: Held-action results, watch-mode queue, tool-calling adapters

- Status: accepted (phase 4 lane R, 2026-12-07)
- Date: 2026-12-07

## Context

ADR 015 left three gaps.
- G14: a held action returned a bare "held until checked" string; tool-calling agents (OpenAI-style loops, LangGraph `ToolNode`) were not checked.
- G15: watch mode sent flagged cases without queuing them, so no false alarms were counted before blocking.
- `InProcessEngine` served only the old rubric calls; the `engine-py` wheel is being removed.

## Decision

- Held action result: `{"status": "held", "action_id", "tool", "args", "note": "runs only after the check passes"}` (`gatework.actions.held_result`).
- `ToolBox.run_tool_call(name, arguments)`: arguments as JSON text or a mapping; returns JSON text for the tool message.
- A failing tool call raises; the agent error sends the case to a person. Not returned to the model as an error message.
- `ToolCallNode` (LangGraph): runs the last message's tool calls through the case's `ToolBox`; LangChain and OpenAI call shapes; answers with plain dict tool messages.
- `AgentRequest.messages()`: fact sheet (`rendered`) as system message, the task, retry reasons. Exposed as `messages` in `agent_from_function` and `messages_key` in `agent_from_runnable`.
- Adapters import no framework.
- Watch mode: a case sent with `would_outcome` not `send` is queued with `outcome: "watch"`; reason and items come from the check that flagged it (pre-check first).
- Every queue item carries `would_outcome`.
- `EscalationQueue.counts()`: flags, watch flags, resolved, false alarms, watch false alarms, one per case, latest line wins.
- `Workflow(tenant=None)` uses the engine's tenant (`Engine(url, tenant=...)`), else `"default"`. Before, the engine's tenant was silently ignored.
- Removed: `engines/inprocess.py`, its `Requirement` and `OutputRule`, and the rubric-era types only it used: `EngineClient`, `Verdict`, `OutputVerdict`, `EvidenceItem`, `ReadMode`, `Verification`, `value_digest`, `UnknownSourceError`, `UnsupportedCapabilityError`.
- Kept: the old RPCs in `proto/` (proto changes need approval).

## Alternatives considered

- Wrap LangGraph's own `ToolNode` with tools bound through a context variable: depends on LangGraph thread and context handling; harder to test without LangGraph.
- Return tool errors to the model, as `ToolNode` does: the model may guess around a failed read.
- Separate watch-flag file: two places to count false alarms.

## Consequences

- Agents carry on after a held action but never see its real result; replies must not claim it is done (the engine checks the reply).
- Queue files gain `watch` items; old lines read with `would_outcome = ""`.
- Callers of the removed types or `InProcessEngine` break.
