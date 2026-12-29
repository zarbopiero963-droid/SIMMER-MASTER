"""R1 v1: bounded offline predicates over a caller-supplied typed snapshot.

No expression execution, provider access, persistence or action dispatch.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import StrEnum
from fractions import Fraction
import hashlib
import json
from math import prod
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
    duration_s: int = 0
    max_gap_s: int = 0


@dataclass(frozen=True)
class Term:
    """One side of a comparison between expressions: a field, a constant, or an operation on other terms."""
    op: str
    terms: tuple["Term", ...] = ()
    field: str | None = None
    max_age: timedelta | None = None
    value: Decimal | None = None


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
_COMPARATORS = frozenset({"EQ", "NEQ", "LT", "LTE", "GT", "GTE", "BETWEEN", "NOT_BETWEEN", "IN", "NOT_IN"})


_CROSS = frozenset({"CROSS_ABOVE", "CROSS_BELOW"})
_SEEN = _CROSS | {"CHANGED"}  # those that remember the observation before
_TEMPORAL = _SEEN | {"FOR", "ONCE"}
_BETWEEN_TERMS = frozenset({"EQ", "NEQ", "LT", "LTE", "GT", "GTE"})
_ARITY = {"ADD": (2, 32), "SUB": (2, 2), "MUL": (2, 32), "DIV": (2, 2), "MIN": (2, 32), "MAX": (2, 32), "ABS": (1, 1)}


def _utc(value):
    if type(value) is not datetime or value.utcoffset() is None:
        raise ValueError("Expected timezone-aware timestamp")
    return value.astimezone(timezone.utc)


def _seconds(value):
    if type(value) is not int or not 1 <= value <= 3600:
        raise ValueError("Expected integer seconds in [1, 3600]")
    return value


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

    def bounded(depth):
        nonlocal count
        count += 1
        if depth > 12 or count > 128:
            raise ValueError("Rule complexity limit exceeded")

    def known(name):
        if type(name) is not str or not _FIELD.fullmatch(name) or name not in fields:
            raise ValueError("Unknown field")
        field = fields[name]
        if (type(field) is not Field or field.kind not in {"decimal", "text", "bool"}
                or type(field.max_age) is not timedelta or field.max_age < timedelta()):
            raise ValueError("Invalid field definition")
        return field

    def term(spec, depth):
        bounded(depth)
        if type(spec) is dict and set(spec) == {"field"}:
            field = known(spec["field"])
            if field.kind != "decimal":
                raise ValueError("Calculations require decimal fields")
            return Term("FIELD", field=spec["field"], max_age=field.max_age)
        if type(spec) is dict and set(spec) == {"value"}:
            return Term("VALUE", value=_value(spec["value"], "decimal"))
        if type(spec) is not dict or set(spec) != {"op", "terms"} or type(spec["op"]) is not str or spec["op"] not in _ARITY:
            raise ValueError("Expected a field, a value or an operation")
        least, most = _ARITY[spec["op"]]
        if type(spec["terms"]) is not list or not least <= len(spec["terms"]) <= most:
            raise ValueError("Invalid operation arity")
        return Term(spec["op"], tuple(term(part, depth + 1) for part in spec["terms"]))

    def build(spec, depth):
        bounded(depth)
        if type(spec) is not dict or type(spec.get("op")) is not str:
            raise ValueError("Expected condition object and operator")
        op = spec["op"]
        if op == "FOR":
            if set(spec) != {"op", "condition", "duration_s", "max_gap_s"}:
                raise ValueError("Expected FOR condition, duration and maximum observation gap")
            return Node(op, children=(build(spec["condition"], depth + 1),),
                        duration_s=_seconds(spec["duration_s"]), max_gap_s=_seconds(spec["max_gap_s"]))
        if op == "ONCE":
            if depth != 1 or set(spec) != {"op", "condition"}:
                raise ValueError("ONCE must wrap the root condition")
            return Node(op, children=(build(spec["condition"], depth + 1),))
        if op in {"AND", "OR", "NOT"}:
            group = spec.get("children")
            if set(spec) != {"op", "children"} or type(group) is not list:
                raise ValueError("Expected group children")
            if not (1 <= len(group) <= (1 if op == "NOT" else 32)):
                raise ValueError("Invalid group arity")
            return Node(op, children=tuple(build(child, depth + 1) for child in group))
        if op in _BETWEEN_TERMS and set(spec) == {"op", "left", "right"}:
            sides = term(spec["left"], depth + 1), term(spec["right"], depth + 1)
            if not any(term_fields(side) for side in sides):
                raise ValueError("Comparison without a field")
            return Node(op, values=sides)
        if op == "EXISTS" and set(spec) == {"op", "field"}:
            field = known(spec["field"])
            return Node(op, field=spec["field"], kind=field.kind, max_age=field.max_age)
        if op == "CHANGED" and set(spec) == {"op", "field", "max_gap_s"}:
            field = known(spec["field"])
            if field.kind != "decimal":
                raise ValueError("Changes require decimal fields")
            return Node(op, field=spec["field"], kind=field.kind, max_age=field.max_age, max_gap_s=_seconds(spec["max_gap_s"]))
        keys = {"op", "field", "value"}
        if op in _CROSS:
            keys.add("max_gap_s")
        if op not in (_COMPARATORS | _CROSS) or set(spec) != keys:
            raise ValueError("Invalid comparison")
        name, raw = spec["field"], spec["value"]
        field = known(name)
        if op in ({"LT", "LTE", "GT", "GTE", "BETWEEN", "NOT_BETWEEN"} | _CROSS) and field.kind != "decimal":
            raise ValueError("Ordered comparisons require decimal fields")
        if op in {"IN", "NOT_IN", "BETWEEN", "NOT_BETWEEN"}:
            if type(raw) is not list or not (
                len(raw) == 2 if op in {"BETWEEN", "NOT_BETWEEN"} else 1 <= len(raw) <= 32
            ):
                raise ValueError("Invalid comparison arity")
            values = tuple(_value(v, field.kind) for v in raw)
            if op in {"BETWEEN", "NOT_BETWEEN"} and values[0] > values[1]:
                raise ValueError("Inverted comparison interval")
        else:
            values = (_value(raw, field.kind),)
        return Node(op, field=name, kind=field.kind, max_age=field.max_age, values=values,
                    max_gap_s=_seconds(spec["max_gap_s"]) if op in _CROSS else 0)

    return Rule(1, build(document["condition"], 1))


def term_fields(term):
    return ({term.field} if term.field else set()).union(*map(term_fields, term.terms))


def node_fields(node) -> set:
    """Every field that this node itself reads, without its children."""
    return ({node.field} if node.field else set()).union(*(term_fields(value) for value in node.values if type(value) is Term))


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


def _stateful(node):
    return node.op in _TEMPORAL or any(_stateful(child) for child in node.children)


def evaluate(rule: Rule, snapshot: Mapping[str, Observation], *, at: datetime) -> Decision:
    """Evaluate a stateless rule. Temporal rules require an ordered stream."""
    if type(rule) is not Rule or rule.version != 1:
        raise ValueError("Expected compiled v1 rule")
    if _stateful(rule.root):
        raise ValueError("Temporal rule requires TemporalEvaluator")
    return _decide(rule.root, snapshot, _utc(at), {}, {}, {}, False)


class TemporalEvaluator:
    """An isolated ordered offline observation stream, one rule and one subject."""

    def __init__(self, rule: Rule):
        if type(rule) is not Rule or rule.version != 1:
            raise ValueError("Expected compiled v1 rule")
        self.rule = rule
        self._last_at = None
        self._starts = {}
        self._previous = {}
        self._watermarks = {}
        self._used = False
        self._eligible = False

    def step(self, snapshot: Mapping[str, Observation], *, at: datetime) -> Decision:
        self._eligible = False
        now = _utc(at)
        if self._last_at is not None and now <= self._last_at:
            raise ValueError("Observations must be strictly increasing")
        starts = self._starts.copy()
        previous = self._previous.copy()
        watermarks = self._watermarks.copy()
        decision = _decide(self.rule.root, snapshot, now, starts, previous, watermarks, self._used)
        self._eligible = self.rule.root.op == "ONCE" and decision.truth == Truth.TRUE
        self._last_at, self._starts, self._previous = now, starts, previous
        self._watermarks = watermarks
        return decision

    def checkpoint(self):
        """Return JSON-shaped state after arbitration, without pending eligibility."""
        if self._last_at is None:
            raise ValueError("No completed observation")
        return {
            "version": 1, "rule": rule_sha256(self.rule), "at": self._last_at.isoformat(),
            "once_used": self._used,
            "starts": [[list(p), start.isoformat(), last.isoformat()]
                       for p, (start, last) in sorted(self._starts.items())],
            "cross": [[list(p), instant.isoformat(), None if p not in self._previous else
                       format(self._previous[p][0], "f")]
                      for p, instant in sorted(self._watermarks.items())],
        }

    @classmethod
    def from_checkpoint(cls, rule, state):
        """Restore a bounded state for this exact rule, without implicitly consuming ONCE."""
        evaluator = cls(rule)
        if (type(state) is not dict or set(state) !=
                {"version", "rule", "at", "once_used", "starts", "cross"}
                or type(state["version"]) is not int or state["version"] != 1
                or state["rule"] != rule_sha256(rule)
                or type(state["once_used"]) is not bool
                or (state["once_used"] and rule.root.op != "ONCE")):
            raise ValueError("Incompatible rule checkpoint")
        last = _checkpoint_time(state["at"])
        paths = {}

        def visit(node, path=()):
            if node.op == "FOR" or node.op in _SEEN:
                paths[path] = node.op
            for i, child in enumerate(node.children):
                visit(child, path + (i,))

        visit(rule.root)
        for group in ("starts", "cross"):
            rows = state[group]
            if type(rows) is not list or len(rows) > len(paths):
                raise ValueError("Invalid checkpoint rows")
            seen = set()
            for row in rows:
                if type(row) is not list or len(row) != 3 or type(row[0]) is not list:
                    raise ValueError("Invalid checkpoint row")
                if len(row[0]) > 12 or any(type(i) is not int for i in row[0]):
                    raise ValueError("Invalid checkpoint path")
                path = tuple(row[0])
                valid_ops = {"FOR"} if group == "starts" else _SEEN
                if path in seen or paths.get(path) not in valid_ops:
                    raise ValueError("Invalid checkpoint path")
                seen.add(path)
                instant = _checkpoint_time(row[1])
                if instant > last:
                    raise ValueError("Future checkpoint observation")
                if group == "starts":
                    if _checkpoint_time(row[2]) != last:
                        raise ValueError("Noncontiguous FOR checkpoint")
                    evaluator._starts[path] = (instant, last)
                else:
                    evaluator._watermarks[path] = instant
                    if row[2] is not None:
                        if type(row[2]) is not str:
                            raise ValueError("Invalid CROSS checkpoint value")
                        evaluator._previous[path] = (_value(row[2], "decimal"), instant)
        evaluator._last_at = last
        evaluator._used = state["once_used"]
        return evaluator

    def consume(self) -> None:
        """Latch ONCE only after the caller selected this row's action."""
        if not self._eligible:
            raise ValueError("No current ONCE decision to consume")
        self._used, self._eligible = True, False


def _checkpoint_time(raw):
    if type(raw) is not str or len(raw) > 32:
        raise ValueError("Invalid checkpoint time")
    value = _utc(datetime.fromisoformat(raw))
    if value.isoformat() != raw:
        raise ValueError("Checkpoint time must be canonical UTC")
    return value


def _observed(name, kind, max_age, snapshot, now):
    """(value, instant, None), or why the observation cannot be used."""
    if name not in snapshot:
        return None, None, "MISSING"
    observation = snapshot[name]
    try:
        if type(observation) is not Observation:
            raise ValueError("Invalid observation")
        instant = _utc(observation.at)
        value = _value(observation.value, kind)
    except (ValueError, OverflowError):
        return None, None, "INVALID"
    age = now - instant
    return value, instant, "FUTURE" if age < timedelta() else "STALE" if age > max_age else None


def _calculate(term, snapshot, now):
    """(exact result, None, None), or why there is none and the field to blame."""
    if term.op == "VALUE":
        return Fraction(term.value), None, None
    if term.op == "FIELD":
        value, _, wrong = _observed(term.field, "decimal", term.max_age, snapshot, now)
        return (None, wrong, term.field) if wrong else (Fraction(value), None, None)
    values = []
    for part in term.terms:
        value, wrong, field = _calculate(part, snapshot, now)
        if wrong:
            return None, wrong, field
        values.append(value)
    if term.op == "ADD":
        return sum(values), None, None
    if term.op == "MUL":
        return prod(values), None, None
    if term.op == "SUB":
        return values[0] - values[1], None, None
    if term.op == "DIV":
        return (values[0] / values[1], None, None) if values[1] else (None, "DIVISION_BY_ZERO", None)
    return abs(values[0]) if term.op == "ABS" else min(values) if term.op == "MIN" else max(values), None, None


def compile_term(spec, fields) -> Term:
    """An amount calculated from at least one field, in the form of one side of a comparison."""
    return compile_rule({"version": 1, "condition": {"op": "GT", "left": spec, "right": {"value": 0}}}, fields).root.values[0]


def calculate(term: Term, snapshot: Mapping[str, Observation], *, at: datetime) -> Fraction | None:
    """The exact result, or None when an observation cannot be used."""
    return _calculate(term, snapshot, _utc(at))[0]


def _decide(root, snapshot, now, starts, previous, watermarks, used):
    def decide(node, path=()):
        op = node.op
        if node.children:
            children = tuple(decide(c, path + (i,)) for i, c in enumerate(node.children))
            truths = tuple(c.truth for c in children)
            if op == "FOR":
                gap = timedelta(seconds=node.max_gap_s)
                old = starts.pop(path, None)
                if truths[0] != Truth.TRUE:
                    return Decision(op, truths[0], "RESET", children=children)
                start = old[0] if old is not None and now - old[1] <= gap else now
                starts[path] = (start, now)
                held = now - start >= timedelta(seconds=node.duration_s)
                return Decision(op, Truth.TRUE if held else Truth.FALSE,
                                "HELD" if held else "WAITING", children=children)
            if op == "ONCE":
                return Decision(op, Truth.FALSE if used else truths[0],
                                "LATCHED" if used else "UNUSED", children=children)
            if op == "AND":
                result = (Truth.FALSE if Truth.FALSE in truths else
                          Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.TRUE)
            elif op == "OR":
                result = (Truth.TRUE if Truth.TRUE in truths else
                          Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.FALSE)
            else:
                result = {Truth.TRUE: Truth.FALSE, Truth.FALSE: Truth.TRUE,
                          Truth.UNKNOWN: Truth.UNKNOWN}[truths[0]]
            return Decision(op, result, "COMBINED", children=children)
        if node.field is None:
            values = []
            for side in node.values:
                value, wrong, field = _calculate(side, snapshot, now)
                if wrong:
                    return Decision(op, Truth.UNKNOWN, wrong, field)
                values.append(value)
            value, threshold = values
        else:
            old = previous.pop(path, None) if op in _CROSS else None
            value, instant, wrong = _observed(node.field, node.kind, node.max_age, snapshot, now)
            if op == "EXISTS":
                return Decision(op, Truth.FALSE if wrong else Truth.TRUE, wrong or "PRESENT", node.field)
            if wrong:
                return Decision(op, Truth.UNKNOWN, wrong, node.field)
            threshold = node.values[0] if node.values else None
        if op == "CHANGED":
            # Several rows can see one observation: the first that sees a new one tells the change, the others none.
            old = previous.get(path)
            if old is not None and instant < old[1]:
                return Decision(op, Truth.UNKNOWN, "NONADVANCING_OBSERVATION", node.field)
            if old is not None and instant == old[1] and value != old[0]:
                # One observation cannot say two things: the first accepted stays, until a newer one.
                return Decision(op, Truth.UNKNOWN, "CONTRADICTORY_OBSERVATION", node.field)
            watermarks[path], previous[path] = instant, (value, instant)
            if old is None or instant - old[1] > timedelta(seconds=node.max_gap_s):
                return Decision(op, Truth.UNKNOWN, "NO_CONTIGUOUS_PREDECESSOR", node.field)
            match = value != old[0]
        elif op in _CROSS:
            # Breaking continuity never licenses a replay of earlier observations.
            if path in watermarks and instant <= watermarks[path]:
                return Decision(op, Truth.UNKNOWN, "NONADVANCING_OBSERVATION", node.field)
            watermarks[path] = instant
            previous[path] = (value, instant)
            if old is None or instant - old[1] > timedelta(seconds=node.max_gap_s):
                return Decision(op, Truth.UNKNOWN, "NO_CONTIGUOUS_PREDECESSOR", node.field)
            match = old[0] <= threshold < value if op == "CROSS_ABOVE" else old[0] >= threshold > value
        elif op == "EQ":
            match = value == threshold
        elif op == "NEQ":
            match = value != threshold
        elif op == "LT":
            match = value < threshold
        elif op == "LTE":
            match = value <= threshold
        elif op == "GT":
            match = value > threshold
        elif op == "GTE":
            match = value >= threshold
        elif op == "BETWEEN":
            match = threshold <= value <= node.values[1]
        elif op == "NOT_BETWEEN":
            match = not threshold <= value <= node.values[1]
        elif op == "IN":
            match = value in node.values
        else:
            match = value not in node.values
        return Decision(op, Truth.TRUE if match else Truth.FALSE, "COMPARED", node.field)

    return decide(root)
