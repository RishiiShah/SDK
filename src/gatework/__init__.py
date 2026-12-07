"""Gatework: checks an AI agent's reply and actions against company records before they go out."""

from gatework.actions import Release, Tool, ToolBox, action, lookup
from gatework.case import Claim, FactSheet, Outcome
from gatework.queue import EscalationItem, EscalationQueue, FlagCounts, Resolution
from gatework.replay import ReplayReport, replay, replay_file
from gatework.strict import Reply, claim
from gatework.trace import Trace, TraceExporter
from gatework.workflow import AgentRequest, RunResult, Workflow

__version__ = "0.1.0"

__all__ = [
    "AgentRequest",
    "Claim",
    "EscalationItem",
    "EscalationQueue",
    "FactSheet",
    "FlagCounts",
    "Outcome",
    "Release",
    "ReplayReport",
    "Reply",
    "Resolution",
    "RunResult",
    "Tool",
    "ToolBox",
    "Trace",
    "TraceExporter",
    "Workflow",
    "__version__",
    "action",
    "claim",
    "lookup",
    "replay",
    "replay_file",
]
