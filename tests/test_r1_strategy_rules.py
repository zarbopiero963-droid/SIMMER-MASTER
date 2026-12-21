from datetime import datetime, timedelta, timezone
import unittest

from simmer_master.strategy_rules import Field, Observation, Truth, compile_rule, evaluate, rule_sha256

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
FIELDS = {name: Field(kind, timedelta(seconds=5)) for name, kind in
          (("price", "decimal"), ("sport", "text"), ("active", "bool"))}


def condition(op, field, value):
    return {"op": op, "field": field, "value": value}


def group(op, *children):
    return {"op": op, "children": list(children)}


def compile_(node):
    return compile_rule({"version": 1, "condition": node}, FIELDS)


class TestRules(unittest.TestCase):
    def test_exact_decimal_and_nested_explanations(self):
        node = group("AND", condition("BETWEEN", "price", ["2.10", "2.50"]),
                     group("OR", condition("IN", "sport", ["soccer", "tennis"]),
                           group("NOT", condition("EQ", "active", True))))
        rule = compile_(node)
        facts = {"price": Observation("2.50", NOW), "sport": Observation("soccer", NOW)}
        result = evaluate(rule, facts, at=NOW)
        self.assertIs(result.truth, Truth.TRUE)
        self.assertEqual(result.children[1].children[1].children[0].reason, "MISSING")
        self.assertEqual(result, evaluate(rule, facts, at=NOW))
        self.assertEqual(rule, compile_(node))
        facts["price"] = Observation("2.500000000001", NOW)
        self.assertIs(evaluate(rule, facts, at=NOW).truth, Truth.FALSE)

    def test_unknown_remains_unknown_when_negated(self):
        rule = compile_(group("NOT", condition("EQ", "active", True)))
        for observation, reason in [
            (None, "INVALID"),
            (Observation(True, NOW + timedelta(seconds=1)), "FUTURE"),
            (Observation(True, NOW - timedelta(seconds=6)), "STALE"),
            (Observation(1, NOW), "INVALID"),
            (Observation(True, NOW.replace(tzinfo=None)), "INVALID"),
        ]:
            with self.subTest(reason=reason):
                result = evaluate(rule, {"active": observation}, at=NOW)
                self.assertIs(result.truth, Truth.UNKNOWN)
                self.assertEqual(result.children[0].reason, reason)

    def test_instant_and_freshness_boundary(self):
        rule = compile_(condition("NEQ", "active", False))
        instant = (NOW - timedelta(seconds=5)).astimezone(timezone(timedelta(hours=2)))
        self.assertIs(evaluate(rule, {"active": Observation(True, instant)}, at=NOW).truth,
                      Truth.TRUE)
        self.assertIs(evaluate(rule, {"active": Observation(True, instant)}, at=NOW +
                               timedelta(microseconds=1)).truth, Truth.UNKNOWN)

    def test_truth_tables(self):
        values = {Truth.TRUE: Observation(True, NOW), Truth.FALSE: Observation(False, NOW)}
        for left in Truth:
            for right in Truth:
                facts = {}
                if left in values:
                    facts["active"] = values[left]
                if right in values:
                    facts["sport"] = Observation("ok" if right == Truth.TRUE else "not", NOW)
                nodes = (condition("EQ", "active", True), condition("EQ", "sport", "ok"))
                minimum = min((left, right), key=(Truth.FALSE, Truth.UNKNOWN, Truth.TRUE).index)
                maximum = max((left, right), key=(Truth.FALSE, Truth.UNKNOWN, Truth.TRUE).index)
                self.assertEqual(evaluate(compile_(group("AND", *nodes)), facts, at=NOW).truth,
                                 minimum)
                self.assertEqual(evaluate(compile_(group("OR", *nodes)), facts, at=NOW).truth,
                                 maximum)

    def test_invalid_configuration_and_bounds(self):
        leaf = condition("EQ", "active", True)
        deep = leaf
        for _ in range(13):
            deep = group("NOT", deep)
        for node in [deep, group("AND", *(leaf for _ in range(33))),
                     group("AND", *[group("AND", *([leaf] * 16)) for _ in range(9)]),
                     group("NOT", leaf, leaf), group("OR"),
                     condition("EQ", "other", True), condition("EQ", "active", 1),
                     condition("BETWEEN", "price", ["2.5", "2.1"]),
                     condition("EQ", "price", 2.1), condition("EQ", "price", "1e2"),
                     condition("LT", "sport", "a"), condition("IN", "sport", [])]:
            with self.subTest(node=node["op"]), self.assertRaises(ValueError):
                compile_(node)
        with self.assertRaises(ValueError):
            compile_rule({"version": True, "condition": leaf}, FIELDS)

    def test_compiled_values_do_not_change_with_configuration(self):
        selection = ["soccer"]
        rule = compile_(condition("NOT_IN", "sport", selection))
        selection.append("tennis")
        self.assertEqual(evaluate(rule, {"sport": Observation("tennis", NOW)}, at=NOW).truth,
                         Truth.TRUE)

    def test_digest_commits_to_compiled_profile_and_normalizes_exact_decimal(self):
        node = condition("EQ", "price", "2.100")
        original = compile_(node)
        equivalent = compile_(condition("EQ", "price", "2.1"))
        self.assertEqual(rule_sha256(original), rule_sha256(equivalent))
        changed = compile_rule({"version": 1, "condition": node},
                               {"price": Field("decimal", timedelta(seconds=6))})
        self.assertNotEqual(rule_sha256(original), rule_sha256(changed))
        with self.assertRaises(ValueError):
            evaluate(original, {}, at=NOW.replace(tzinfo=None))
