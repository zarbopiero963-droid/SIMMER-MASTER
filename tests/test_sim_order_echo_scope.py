"""F1 (independent review of #96), assigned to 102-B: missing echoes.

Only the provider lane of a real write may accept a response without the
`venue`, `action` or `dry_run` echo, and then only as INVIATO without any
quantity. The fixture lane and every preview refuse it.
"""
import json
import unittest
from decimal import Decimal

from simmer_master.execution.sim_order import Order, _project
from simmer_master.rest_reads import HttpResponse, ProviderError

PIN = "fixture-agent"
FULL = {"success": True, "venue": "sim", "action": "buy", "side": "yes", "market_id": "market-a",
        "dry_run": False, "trade_id": "trade-a", "shares_bought": 2.5, "cost": 10,
        "new_price": 0.5, "fill_status": "filled"}


def order(dry_run):
    return Order.parse({"market_id": "market-a", "side": "yes", "action": "buy", "venue": "sim",
                        "dry_run": dry_run, "idempotency_key": "echo-scope-key-0001", "amount": "10"})


def response(body):
    return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(body).encode())


class MissingEcho(unittest.TestCase):
    def test_fixture_lane_refuses_a_missing_echo(self):
        for field in ("venue", "action", "dry_run"):
            with self.subTest(field=field):
                body = {k: v for k, v in FULL.items() if k != field}
                with self.assertRaises(ProviderError) as raised:
                    _project(response(body), order(False))
                self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_preview_refuses_a_missing_echo_on_every_lane(self):
        preview = {k: v for k, v in FULL.items() if k not in ("trade_id", "shares_bought", "cost",
                                                             "fill_status")}
        preview.update(dry_run=True, shares_bought=2.5, cost=10)
        for field in ("venue", "action", "dry_run"):
            for pin in (None, PIN):
                with self.subTest(field=field, provider_pin=pin):
                    body = {k: v for k, v in preview.items() if k != field}
                    with self.assertRaises(ProviderError) as raised:
                        _project(response(body), order(True), provider_pin=pin)
                    self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_provider_lane_missing_echo_never_carries_a_quantity(self):
        # A complete, fully filled response would carry the quantity ...
        self.assertEqual(_project(response(FULL), order(False), provider_pin=PIN)[:2], ("trade-a", "2.5"))
        # ... but without an echo only the lookup reference survives.
        for field in ("venue", "action", "dry_run"):
            with self.subTest(field=field):
                body = {k: v for k, v in FULL.items() if k != field}
                trade_id, quantity, price = _project(response(body), order(False), provider_pin=PIN)
                self.assertEqual((trade_id, quantity, price), ("trade-a", None, None))

    def test_provider_lane_wrong_echo_is_still_refused(self):
        for field, value in (("venue", "polymarket"), ("action", "sell"), ("dry_run", True)):
            with self.subTest(field=field):
                with self.assertRaises(ProviderError) as raised:
                    _project(response(dict(FULL, **{field: value})), order(False), provider_pin=PIN)
                self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")


if __name__ == "__main__":
    unittest.main()
