"""Gatework: wire a context engine and deterministic gates into AI agents."""

from gatework.rules import Block, Escalate, Rule, ToolCall, rule
from gatework.trace import Trace
from gatework.workflow import AgentRequest, RunResult, TransitionError, Workflow

__version__ = "0.1.0"

__all__ = [
    "AgentRequest",
    "Block",
    "Escalate",
    "Rule",
    "RunResult",
    "ToolCall",
    "Trace",
    "TransitionError",
    "Workflow",
    "__version__",
    "rule",
]
