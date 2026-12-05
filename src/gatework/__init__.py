"""Gatework: wire a context engine and deterministic gates into AI agents."""

from gatework.queue import EscalationItem, EscalationQueue
from gatework.rules import Block, Escalate, Rule, ToolCall, rule
from gatework.trace import Trace, TraceExporter
from gatework.workflow import (
    AgentRequest,
    Release,
    RunResult,
    ToolCallRefused,
    TransitionError,
    Workflow,
)

__version__ = "0.1.0"

__all__ = [
    "AgentRequest",
    "Block",
    "Escalate",
    "EscalationItem",
    "EscalationQueue",
    "Release",
    "Rule",
    "RunResult",
    "ToolCall",
    "ToolCallRefused",
    "Trace",
    "TraceExporter",
    "TransitionError",
    "Workflow",
    "__version__",
    "rule",
]
