from datetime import datetime, timedelta, timezone
import unittest
import json

from simmer_master.strategy_rules import Field, Observation, TemporalEvaluator, Truth, compile_rule, evaluate, rule_sha256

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

    def test_temporal_syntax_rejects_bad_durations_fields_and_nested_once(self):
        leaf = condition("EQ", "active", True)
        once = {"op": "ONCE", "condition": leaf}
        cases = [group("NOT", once), {"op": "FOR", "condition": leaf, "duration_s": True,
                                     "max_gap_s": 1},
                 {"op": "FOR", "condition": leaf, "duration_s": 2, "max_gap_s": 0},
                 {"op": "CROSS_ABOVE", "field": "sport", "value": "a", "max_gap_s": 1},
                 {"op": "CROSS_BELOW", "field": "price", "value": "1.00", "max_gap_s": 3601}]
        for item in cases:
            with self.subTest(op=item["op"]), self.assertRaises(ValueError):
                compile_(item)
        with self.assertRaises(ValueError):
            evaluate(compile_(once), {"active": Observation(True, NOW)}, at=NOW)

    def test_for_unknown_resets_and_out_of_order_never_advances(self):
        from simmer_master.strategy_rules import TemporalEvaluator
        node = {"op": "FOR", "condition": condition("EQ", "active", True),
                "duration_s": 2, "max_gap_s": 1}
        engine = TemporalEvaluator(compile_(node))
        truths = []
        for offset in range(5):
            at = NOW + timedelta(seconds=offset)
            obs = {"active": Observation(True, at)} if offset != 1 else {}
            truths.append(engine.step(obs, at=at).truth)
        self.assertEqual(truths, [Truth.FALSE, Truth.UNKNOWN, Truth.FALSE, Truth.FALSE, Truth.TRUE])
        with self.assertRaises(ValueError):
            engine.step({}, at=at.astimezone(timezone(timedelta(hours=2))))
        with self.assertRaises(ValueError):
            engine.step({}, at=at.replace(tzinfo=None))
        self.assertIs(engine.step({"active": Observation(True, at + timedelta(seconds=1))},
                                  at=at + timedelta(seconds=1)).truth, Truth.TRUE)

    def test_cross_below_equality_and_future_observation_reset(self):
        from simmer_master.strategy_rules import TemporalEvaluator
        node = {"op": "CROSS_BELOW", "field": "price", "value": "2.1", "max_gap_s": 1}
        engine = TemporalEvaluator(compile_(node))
        second = timedelta(seconds=1)
        results = []
        for step, (value, future) in enumerate((("2.4", 0), ("2.1", 0), ("2.0", 0),
                                               ("2.4", 0), ("2.0", 1), ("2.0", 0))):
            at = NOW + step * second
            results.append(engine.step({"price": Observation(value, at + future * second)}, at=at).truth)
        self.assertEqual(results, [Truth.UNKNOWN, Truth.FALSE, Truth.TRUE, Truth.FALSE,
                                   Truth.UNKNOWN, Truth.UNKNOWN])

    def test_cross_retains_event_watermark_after_reordered_or_missing_delivery(self):
        from simmer_master.strategy_rules import TemporalEvaluator
        node = {"op": "CROSS_ABOVE", "field": "price", "value": "2.1", "max_gap_s": 10}
        engine = TemporalEvaluator(compile_rule(
            {"version": 1, "condition": node}, {"price": Field("decimal", timedelta(seconds=30))}))
        results = []
        # Older arrivals cannot reseed after continuity was cleared by a late delivery,
        # even if they are still within the configured maximum age.
        for evaluation_s, source_s, quote in ((3, 3, "2.2"), (4, 1, "2.0"),
                                             (5, None, None), (6, 1, "2.0"),
                                             (7, 2, "2.2"), (8, 8, "2.0"), (9, 9, "2.2")):
            at = NOW + timedelta(seconds=evaluation_s)
            obs = {} if source_s is None else {
                "price": Observation(quote, NOW + timedelta(seconds=source_s))}
            results.append(engine.step(obs, at=at).truth)
        self.assertEqual(results, [Truth.UNKNOWN] * 6 + [Truth.TRUE])

    def test_for_samples_current_snapshot_only_while_source_is_fresh(self):
        from simmer_master.strategy_rules import TemporalEvaluator
        node = {"op": "FOR", "condition": condition("EQ", "active", True),
                "duration_s": 2, "max_gap_s": 1}
        engine = TemporalEvaluator(compile_rule(
            {"version": 1, "condition": node}, {"active": Field("bool", timedelta(seconds=2))}))
        same_fact = {"active": Observation(True, NOW)}
        observe = lambda s: engine.step(same_fact, at=NOW + timedelta(seconds=s)).truth
        self.assertEqual([observe(s) for s in range(4)],
                         [Truth.FALSE, Truth.FALSE, Truth.TRUE, Truth.UNKNOWN])


class TestTemporalCheckpoint(unittest.TestCase):
    def test_roundtrip_preserves_for_and_cross_watermark_across_a_gap(self):
        cross = condition("CROSS_ABOVE", "price", "2.000000000001") | {"max_gap_s": 5}
        held = {"op": "FOR", "duration_s": 2, "max_gap_s": 2,
                "condition": condition("EQ", "active", True)}
        rule = compile_(group("AND", held, cross))
        uninterrupted = TemporalEvaluator(rule)

        def step(engine, second, price=None, price_second=None):
            at = NOW + timedelta(seconds=second)
            facts = {"active": Observation(True, at)}
            if price is not None:
                observed_at = at if price_second is None else NOW + timedelta(seconds=price_second)
                facts["price"] = Observation(price, observed_at)
            return engine.step(facts, at=at)

        step(uninterrupted, 0, "2.000000000000")
        step(uninterrupted, 1)
        state = json.loads(json.dumps(uninterrupted.checkpoint()))
        restored = TemporalEvaluator.from_checkpoint(rule, state)
        a = step(uninterrupted, 2, "3", 0)
        b = step(restored, 2, "3", 0)
        self.assertEqual(a, b)
        self.assertEqual(b.children[0].reason, "HELD")
        self.assertEqual(b.children[1].reason, "NONADVANCING_OBSERVATION")
        self.assertEqual(step(restored, 3, "2"), step(uninterrupted, 3, "2"))
        self.assertEqual(step(restored, 4, "2.000000000002"),
                         step(uninterrupted, 4, "2.000000000002"))
        self.assertEqual(restored.checkpoint(), uninterrupted.checkpoint())

    def test_rejects_other_rule_duplicate_path_and_future_time(self):
        rule = compile_(condition("CROSS_ABOVE", "price", 2) | {"max_gap_s": 5})
        stream = TemporalEvaluator(rule)
        stream.step({"price": Observation("2.50", NOW)}, at=NOW)
        blob = stream.checkpoint()
        cases = [
            (compile_(condition("GT", "price", 2)), blob),
            (rule, blob | {"cross": blob["cross"] * 2}),
            (rule, blob | {"cross": [[[], (NOW + timedelta(seconds=1)).isoformat(), "2"]]}),
            (rule, blob | {"cross": [[[True], NOW.isoformat(), "2"]]}),
            (rule, blob | {"once_used": True}),
        ]
        for compiled, state in cases:
            with self.subTest(state=state), self.assertRaises(ValueError):
                TemporalEvaluator.from_checkpoint(compiled, state)
