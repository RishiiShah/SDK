"""A tiny, safe subset of CEL for the in-memory engine (tests and demos only).

The real engine runs full CEL. This covers what output checks typically need:

    output.a == evidence['src'].b      == != < <= > >=    && || !    'x' in list_or_map
    literals: 'text' "text" 12 1.5 true false            parentheses

It is a recursive-descent parser over a fixed token set: no ``eval``, no attribute access beyond
dict keys, nothing executes. Anything outside the subset, a missing field, a type mismatch in an
ordering comparison, or a non-boolean result raises :class:`ExpressionError`, so an unsupported
check can never pass silently.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


class ExpressionError(Exception):
    """The expression is invalid, unsupported, or could not be evaluated."""


_TOKEN = re.compile(
    r"\s*(?:"
    r"(?P<number>\d+(?:\.\d+)?)"
    r"|(?P<string>'[^'\\]*'|\"[^\"\\]*\")"
    r"|(?P<op>==|!=|<=|>=|&&|\|\||[<>!().\[\]])"
    r"|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
    r")"
)


@dataclass(frozen=True)
class _Tok:
    kind: str
    text: str


def _tokenize(text: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        match = _TOKEN.match(text, pos)
        if not match or match.end() == pos:
            raise ExpressionError(f"unsupported syntax at {text[pos : pos + 10]!r}")
        kind = match.lastgroup or ""
        tokens.append(_Tok(kind, match.group(kind)))
        pos = match.end()
    return tokens


_MISSING = object()


class _Parser:
    def __init__(self, text: str, variables: dict[str, Any]) -> None:
        self.tokens = _tokenize(text)
        self.pos = 0
        self.vars = variables

    def peek(self) -> _Tok | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def take(self, text: str | None = None) -> _Tok:
        tok = self.peek()
        if tok is None or (text is not None and tok.text != text):
            raise ExpressionError(f"expected {text or 'more input'}")
        self.pos += 1
        return tok

    def parse(self) -> Any:
        if not self.tokens:
            raise ExpressionError("empty expression")
        value = self.or_()
        if self.peek() is not None:
            raise ExpressionError(f"unexpected {self.peek().text!r}")  # type: ignore[union-attr]
        return value

    def or_(self) -> Any:
        left = self.and_()
        while self.peek() and self.peek().text == "||":  # type: ignore[union-attr]
            self.take()
            right = self.and_()
            left = _bool(left) or _bool(right)
        return left

    def and_(self) -> Any:
        left = self.unary()
        while self.peek() and self.peek().text == "&&":  # type: ignore[union-attr]
            self.take()
            right = self.unary()
            left = _bool(left) and _bool(right)
        return left

    def unary(self) -> Any:
        if self.peek() and self.peek().text == "!":  # type: ignore[union-attr]
            self.take()
            return not _bool(self.unary())
        return self.comparison()

    def comparison(self) -> Any:
        left = self.primary()
        tok = self.peek()
        if tok and tok.kind == "op" and tok.text in {"==", "!=", "<", "<=", ">", ">="}:
            self.take()
            return _compare(tok.text, left, self.primary())
        if tok and tok.kind == "name" and tok.text == "in":
            self.take()
            container = self.primary()
            if not isinstance(container, (list, dict)):
                raise ExpressionError("`in` needs a list or a map")
            return left in container
        return left

    def primary(self) -> Any:
        tok = self.take()
        if tok.kind == "number":
            value: Any = float(tok.text) if "." in tok.text else int(tok.text)
        elif tok.kind == "string":
            value = tok.text[1:-1]
        elif tok.text == "(":
            value = self.or_()
            self.take(")")
        elif tok.kind == "name" and tok.text in {"true", "false"}:
            value = tok.text == "true"
        elif tok.kind == "name" and tok.text in self.vars:
            value = self.vars[tok.text]
        else:
            raise ExpressionError(f"unknown name {tok.text!r}")
        return self.selectors(value)

    def selectors(self, value: Any) -> Any:
        while self.peek() and self.peek().text in {".", "["}:  # type: ignore[union-attr]
            if self.take().text == ".":
                field = self.take()
                if field.kind != "name" or field.text.startswith("_"):
                    raise ExpressionError(f"bad field name {field.text!r}")
                key = field.text
            else:
                key_tok = self.take()
                if key_tok.kind != "string":
                    raise ExpressionError("only string keys are supported in [...]")
                key = key_tok.text[1:-1]
                self.take("]")
            value = value.get(key, _MISSING) if isinstance(value, dict) else _MISSING
            if value is _MISSING:
                raise ExpressionError(f"no such key: {key}")
        return value


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ExpressionError("expected a boolean")
    return value


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _compare(op: str, a: Any, b: Any) -> bool:
    if op in {"==", "!="}:
        same = (a == b) if (_is_number(a) == _is_number(b)) else False
        return same if op == "==" else not same
    if not ((_is_number(a) and _is_number(b)) or (isinstance(a, str) and isinstance(b, str))):
        raise ExpressionError(f"cannot order {type(a).__name__} and {type(b).__name__}")
    result: bool = {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    return result


def evaluate(expression: str, variables: dict[str, Any]) -> bool:
    """Evaluate a boolean expression. Raises ExpressionError on anything unsupported."""
    result = _Parser(expression, variables).parse()
    if not isinstance(result, bool):
        raise ExpressionError("the expression did not return true or false")
    return result
