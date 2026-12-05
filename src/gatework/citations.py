"""Citation check: every fact in a free-text answer must come from the context bundle.

The agent writes placeholders such as ``{E1.total}`` instead of values, and this module fills them
in from the bundle, so a cited value cannot be misquoted. The check is deterministic: no model
judges the answer. It flags placeholders that do not resolve, citations of inferred records, and
any token outside a placeholder that contains a digit (amounts, dates, ids, counts), because those
are the facts an agent most often invents.

Known limit: a fact written without digits (a carrier name, a weekday, a status word) is not
detected when it is not cited.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from gatework.bundle import _MISSING, Bundle
from gatework.evidence import Provenance

_PLACEHOLDER = re.compile(r"\{(E\d+)\.([A-Za-z_][\w-]*(?:\.[A-Za-z_][\w-]*)*)\}")
_DIGIT_TOKEN = re.compile(r"\S*\d\S*")
_EDGE_PUNCTUATION = ".,;:!?()[]\"'"


def _uncited(text: str, known: frozenset[str]) -> list[str]:
    tokens = (token.strip(_EDGE_PUNCTUATION) for token in _DIGIT_TOKEN.findall(text))
    return [f"uncited fact {token!r}" for token in tokens if token not in known]


@dataclass(frozen=True)
class Citation:
    record: str
    path: str
    value: Any


@dataclass(frozen=True)
class CitationResult:
    text: str  # the answer with every resolvable placeholder replaced by its value
    citations: tuple[Citation, ...]
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems

    def to_trace(self) -> dict[str, Any]:
        return {
            "citations": [f"{c.record}.{c.path}" for c in self.citations],
            "problems": list(self.problems),
        }


def _show(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def check_citations(template: str, bundle: Bundle, known: Iterable[Any] = ()) -> CitationResult:
    """Fill ``{E<n>.<field>}`` placeholders from ``bundle`` and report what cannot be trusted.

    ``known`` holds values the caller supplied (the step context, such as the customer's order id).
    Repeating one of them is not an invented fact, so those tokens are not flagged.
    """
    known_tokens = frozenset(_show(v) for v in known)
    citations: list[Citation] = []
    problems: list[str] = []

    def fill(match: re.Match[str]) -> str:
        record_id, path = match.group(1), match.group(2)
        record = bundle.record(record_id)
        if record is None:
            problems.append(f"{match.group(0)} cites a record that is not in the evidence")
            return match.group(0)
        value = record.lookup(path)
        if value is _MISSING:
            problems.append(f"{match.group(0)}: {record.source} has no field {path!r}")
            return match.group(0)
        if record.provenance is Provenance.INFERRED:
            problems.append(f"{match.group(0)} cites inferred evidence from {record.source}")
        citations.append(Citation(record_id, path, value))
        return _show(value)

    pieces: list[str] = []
    last = 0
    for match in _PLACEHOLDER.finditer(template):
        literal = template[last : match.start()]
        problems.extend(_uncited(literal, known_tokens))
        pieces.append(literal)
        pieces.append(fill(match))
        last = match.end()
    tail = template[last:]
    problems.extend(_uncited(tail, known_tokens))
    pieces.append(tail)
    return CitationResult("".join(pieces), tuple(citations), tuple(problems))
