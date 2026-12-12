"""Offline-only executable PR06 preview contract checks."""
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from simmer_master.execution.sim_preview import (PreviewRejected, preview_fixture_order,
                                                 validate_synthetic_preview)

_SCOPE = "fixture-test-tenant"
_ROOT = Path(__file__).resolve().parents[1]
_BUY = {
    "market_id": "fixture-market", "action": "buy", "side": "yes", "amount": "1",
    "venue": "sim", "dry_run": True, "idempotency_key": "fixture-request-0001",
}


class SyntheticPreviewChecks(unittest.TestCase):
    def expect_denial(self, payload, code):
        with self.assertRaises(PreviewRejected) as caught:
            preview_fixture_order(payload, fixture_scope=_SCOPE)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_exact_frozen_contract_examples_and_fixture_result(self):
        try:
            from jsonschema import Draft202012Validator
        except ModuleNotFoundError as e:
            self.skipTest(f"JSON Schema runner unavailable: {e.name}. This is not PASS.")
        specs = json.loads((_ROOT / "contracts/mcp/tools-02.json").read_text())
        spec = next(row for row in specs if row["name"] == "sm_sim_order")
        input_validator = Draft202012Validator(spec["inputSchema"])
        output_validator = Draft202012Validator(spec["outputSchema"])
        input_validator.validate(_BUY)
        value = preview_fixture_order(_BUY, fixture_scope=_SCOPE)
        output_validator.validate(value)
        self.assertEqual(spec["owner"], "PR06")
        self.assertEqual(spec["execution_class"], "SIM_WRITE_AUTH_GATED")
        self.assertEqual(value["data"]["legs"][0]["state"], "preview")
        self.assertIsNone(value["data"]["legs"][0]["fill_price"])
        self.assertIsNone(value["data"]["legs"][0]["filled_shares"])
        self.assertIsNone(value["data"]["receipt_ref"])
        self.assertEqual(value["data"]["reconciliation"], "not_applicable")
        self.assertEqual(value["source"], "local_fixture")
        self.assertNotIn("evidence_ref", value)

    def test_buy_sell_and_yes_no_keep_distinct_units(self):
        sell = {k: v for k, v in _BUY.items() if k != "amount"}
        sell.update(action="sell", side="no", shares="0.1234567890123456789010")
        self.assertEqual(validate_synthetic_preview(_BUY).unit, "SIM")
        received = validate_synthetic_preview(sell)
        self.assertEqual((received.side, received.unit, received.quantity),
                         ("no", "shares", "0.123456789012345678901"))
        self.assertEqual(preview_fixture_order(sell, fixture_scope=_SCOPE)["data"]["state"], "preview")

    def test_exact_shape_rejects_mixed_amount_shares_and_hidden_rules(self):
        for changed in [
            {"shares": "1"}, {"amount": 1}, {"amount": "NaN"}, {"amount": "Infinity"},
            {"amount": "0"}, {"amount": "0.00"}, {"amount": "01"}, {"amount": " 1"},
            {"amount": "1."}, {"amount": "+1"}, {"amount": "-1"}, {"amount": "1e2"},
            {"amount": "1\n"}, {"amount": "１"}, {"amount": "1" * 101},
            {"side": "YES"}, {"side": []}, {"action": []}, {"action": "sell"},
            {"order_type": "FAK"}, {"price": "0.4"}, {"market_id": "fixture-a", "url": "https://not-called.invalid/"},
        ]:
            with self.subTest(changed=changed):
                self.expect_denial(_BUY | changed, "VALIDATION_ERROR")

    def test_venue_and_dry_run_fail_closed_no_truthiness(self):
        for changed in [
            {"venue": "polymarket"}, {"venue": "kalshi"}, {"venue": "sandbox"},
            {"venue": "auto"}, {"venue": "all"}, {"venue": ["sim"]},
            {"dry_run": False}, {"dry_run": 1}, {"dry_run": "true"}, {"dry_run": None},
        ]:
            with self.subTest(changed=changed):
                self.expect_denial(_BUY | changed, "POLICY_DENIED")
        for missing in ("venue", "dry_run", "idempotency_key", "side", "market_id"):
            self.expect_denial({k: v for k, v in _BUY.items() if k != missing}, "VALIDATION_ERROR")

    def test_fixture_identifiers_required_and_error_never_echoes_input(self):
        for changed in [
            {"market_id": "not-a-fixture"}, {"idempotency_key": "non-fixture-secret-example"},
            {"market_id": "fixture-a\n"}, {"idempotency_key": "fixture-x" + "t" * 250},
        ]:
            with self.subTest(changed=changed):
                err = self.expect_denial(_BUY | changed, "POLICY_DENIED")
                self.assertNotIn(next(iter(changed.values())), str(err))
        with self.assertRaises(PreviewRejected):
            preview_fixture_order(_BUY, fixture_scope="actual-account-not-allowed")

    def test_fixture_digest_scope_and_payload_bound_but_not_write_dedupe(self):
        with patch.object(socket.socket, "connect", side_effect=AssertionError("unexpected egress")):
            original = preview_fixture_order(_BUY, fixture_scope=_SCOPE)
            self.assertEqual(original, preview_fixture_order(_BUY | {"amount": "1.00"}, fixture_scope=_SCOPE))
            for changed in ({"amount": "2"}, {"side": "no"}, {"market_id": "fixture-other"},
                            {"idempotency_key": "fixture-another-key"}):
                result = preview_fixture_order(_BUY | changed, fixture_scope=_SCOPE)
                self.assertNotEqual(original["request_id"], result["request_id"])
            other = preview_fixture_order(_BUY, fixture_scope="fixture-other-tenant")
            self.assertNotEqual(original["request_id"], other["request_id"])

    def test_input_and_return_are_unshared(self):
        payload = dict(_BUY)
        original = preview_fixture_order(payload, fixture_scope=_SCOPE)
        original["data"]["legs"].clear()
        self.assertEqual(payload, _BUY)
        self.assertEqual(len(preview_fixture_order(payload, fixture_scope=_SCOPE)["data"]["legs"]), 1)
