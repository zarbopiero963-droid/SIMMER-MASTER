"""R1 v1: bounded offline predicates over a caller-supplied typed snapshot.

No expression execution, provider access, persistence or action dispatch.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
import hashlib
import json
import re
from typing import Mapping


class Truth(StrEnum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class Field:
    kind: str
    max_age: timedelta


@dataclass(frozen=True)
class Observation:
    value: object
    at: datetime


@dataclass(frozen=True)
class Node:
    op: str
    children: tuple["Node", ...] = ()
    field: str | None = None
    kind: str | None = None
    max_age: timedelta | None = None
    values: tuple = ()


@dataclass(frozen=True)
class Rule:
    version: int
    root: Node


@dataclass(frozen=True)
class Decision:
    op: str
    truth: Truth
    reason: str
    field: str | None = None
    children: tuple["Decision", ...] = ()


_DECIMAL = re.compile(r"-?(?:0|[1-9][0-9]{0,17})(?:\.[0-9]{1,12})?")
_FIELD = re.compile(r"[a-z][a-z0-9_.]{0,63}")
_COMPARATORS = frozenset({"EQ", "NEQ", "LT", "LTE", "GT", "GTE", "BETWEEN", "IN", "NOT_IN"})


def _value(value, kind):
    if kind == "decimal":
        if type(value) is int and abs(value) < 10**18:
            return Decimal(value)
        if type(value) is str and _DECIMAL.fullmatch(value):
            return Decimal(value)
    elif kind == "text":
        if type(value) is str and 0 < len(value) <= 256:
            return value
    elif kind == "bool" and type(value) is bool:
        return value
    raise ValueError(f"Invalid {kind} value")


def compile_rule(document: dict, fields: Mapping[str, Field]) -> Rule:
    """Compile explicit JSON-shaped input against an allowlist of snapshot fields."""
    if type(document) is not dict or set(document) != {"version", "condition"}:
        raise ValueError("Expected rule version and condition")
    if type(document["version"]) is not int or document["version"] != 1:
        raise ValueError("Unsupported rule version")
    count = 0

    def build(spec, depth):
        nonlocal count
        count += 1
        if depth > 12 or count > 128:
            raise ValueError("Rule complexity limit exceeded")
        if type(spec) is not dict or type(spec.get("op")) is not str:
            raise ValueError("Expected condition object and operator")
        op = spec["op"]
        if op in {"AND", "OR", "NOT"}:
            group = spec.get("children")
            if set(spec) != {"op", "children"} or type(group) is not list:
                raise ValueError("Expected group children")
            if not (1 <= len(group) <= (1 if op == "NOT" else 32)):
                raise ValueError("Invalid group arity")
            return Node(op, children=tuple(build(child, depth + 1) for child in group))
        if op not in _COMPARATORS or set(spec) != {"op", "field", "value"}:
            raise ValueError("Invalid comparison")
        name, raw = spec["field"], spec["value"]
        if type(name) is not str or not _FIELD.fullmatch(name) or name not in fields:
            raise ValueError("Unknown field")
        field = fields[name]
        if (type(field) is not Field or field.kind not in {"decimal", "text", "bool"}
                or type(field.max_age) is not timedelta or field.max_age < timedelta()):
            raise ValueError("Invalid field definition")
        if op in {"LT", "LTE", "GT", "GTE", "BETWEEN"} and field.kind != "decimal":
            raise ValueError("Ordered comparisons require decimal fields")
        if op in {"IN", "NOT_IN", "BETWEEN"}:
            if type(raw) is not list or not (
                len(raw) == 2 if op == "BETWEEN" else 1 <= len(raw) <= 32
            ):
                raise ValueError("Invalid comparison arity")
            values = tuple(_value(v, field.kind) for v in raw)
            if op == "BETWEEN" and values[0] > values[1]:
                raise ValueError("Inverted comparison interval")
        else:
            values = (_value(raw, field.kind),)
        return Node(op, field=name, kind=field.kind, max_age=field.max_age, values=values)

    return Rule(1, build(document["condition"], 1))


def content_sha256(document) -> str:
    """Versioned representation primitives for evidence of offline runs."""
    def canonical(value):
        if type(value) is Decimal:
            # Avoid Decimal.normalize() rounding with the ambient context.
            exact = format(value, "f")
            if "." in exact:
                exact = exact.rstrip("0").rstrip(".")
            return "0" if exact == "-0" else exact
        if type(value) is timedelta:
            return value // timedelta(microseconds=1)
        raise TypeError("Unsupported digest value")

    raw = json.dumps(document, default=canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def rule_sha256(rule: Rule) -> str:
    """Commit to the compiled version, operator structure and relevant profiles."""
    if type(rule) is not Rule or rule.version != 1:
        raise ValueError("Expected compiled v1 rule")
    return content_sha256(asdict(rule))


def evaluate(rule: Rule, snapshot: Mapping[str, Observation], *, at: datetime) -> Decision:
    """Evaluate every child in declared order with three-valued logic.

    Values missing, invalid, stale or not yet observed are unknown. A date at
    the freshness cutoff is still valid. Timestamps are compared as instants.
    """
    def utc(t):
        if type(t) is not datetime or t.utcoffset() is None:
            raise ValueError("Expected timezone-aware timestamp")
        return t.astimezone(timezone.utc)

    now = utc(at)
    if type(rule) is not Rule or rule.version != 1:
        raise ValueError("Expected compiled v1 rule")

    def decide(node):
        if node.children:
            children = tuple(decide(c) for c in node.children)
            truths = tuple(c.truth for c in children)
            if node.op == "AND":
                result = (Truth.FALSE if Truth.FALSE in truths else
                          Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.TRUE)
            elif node.op == "OR":
                result = (Truth.TRUE if Truth.TRUE in truths else
                          Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.FALSE)
            else:
                result = {Truth.TRUE: Truth.FALSE, Truth.FALSE: Truth.TRUE,
                          Truth.UNKNOWN: Truth.UNKNOWN}[truths[0]]
            return Decision(node.op, result, "COMBINED", children=children)
        if node.field not in snapshot:
            return Decision(node.op, Truth.UNKNOWN, "MISSING", node.field)
        observation = snapshot[node.field]
        try:
            if type(observation) is not Observation:
                raise ValueError("Invalid observation")
            instant = utc(observation.at)
            value = _value(observation.value, node.kind)
        except (ValueError, OverflowError):
            return Decision(node.op, Truth.UNKNOWN, "INVALID", node.field)
        age = now - instant
        if age < timedelta():
            return Decision(node.op, Truth.UNKNOWN, "FUTURE", node.field)
        if age > node.max_age:
            return Decision(node.op, Truth.UNKNOWN, "STALE", node.field)
        threshold = node.values[0]
        if node.op == "EQ":
            match = value == threshold
        elif node.op == "NEQ":
            match = value != threshold
        elif node.op == "LT":
            match = value < threshold
        elif node.op == "LTE":
            match = value <= threshold
        elif node.op == "GT":
            match = value > threshold
        elif node.op == "GTE":
            match = value >= threshold
        elif node.op == "BETWEEN":
            match = threshold <= value <= node.values[1]
        elif node.op == "IN":
            match = value in node.values
        else:
            match = value not in node.values
        return Decision(node.op, Truth.TRUE if match else Truth.FALSE, "COMPARED", node.field)

    return decide(rule.root)
