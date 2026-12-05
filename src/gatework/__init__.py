"""Gatework: wire a context engine and deterministic gates into AI agents."""

from gatework.bundle import Bundle, BundleRecord
from gatework.citations import Citation, CitationResult, check_citations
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
    "Bundle",
    "BundleRecord",
    "Citation",
    "CitationResult",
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
    "check_citations",
    "rule",
]
