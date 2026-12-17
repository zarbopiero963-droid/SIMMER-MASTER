"""Same synthetic ledger across SIM fixture open, partial close, final close."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import httpx

from pr07_portfolio_runtime_test import Fixture, KEY, PIN, POSITION, TRADE
from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrderLimits, SimOrders, SimPost
from simmer_master.rest_reads import ProviderError
from simmer_master.settlement_sim import CashoutObservation, SimClose, safe_position_ref
from simmer_master.storage.journal import Journal

D = Decimal
MARKET = "market-a"
POSITION_REF = safe_position_ref(PIN, MARKET, "yes")
WINDOW = {"since": "2025-12-31T23:59:00Z", "until": "2026-01-01T00:01:00Z"}


class FixtureLifecycle(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.journal = Journal(self.root, "fixture-lifecycle", create=True)
        self.f = Fixture()
        self.balance = D("100")
        self.position = D("0")
        self.trade_rows = []
        self.post_count = 0
        self.snapshot = {}
        self.publish_fixture()

    def publish_fixture(self):
        self.f.payloads["/api/sdk/portfolio"] = {
            "sim": {"balance": float(self.balance), "positions_count": int(self.position > 0)}
        }
        self.f.payloads["/api/sdk/positions"] = {
            "positions": [dict(POSITION, shares_yes=float(self.position))] if self.position else []
        }
        self.f.payloads["/api/sdk/trades"] = {
            "trades": list(self.trade_rows), "total_count": len(self.trade_rows)
        }

    def read_state(self):
        cash = D(self.f.portfolio.portfolio(venue="sim")["sim"]["balance"])
        positions = self.f.portfolio.positions(venue="sim")["positions"]
        shares = sum((D(row["shares"]) for row in positions), D(0))
        ledger = self.f.portfolio.trades(venue="sim", page_size=10, **WINDOW)["records"]
        return cash, shares, ledger

    def service(self, order, *, trade_id, shares, gross, fee, attest=None, limits=None):
        current = Order.parse(order)
        is_buy = order["action"] == "buy"

        def dispatch(request):
            request_data = json.loads(request.content, parse_float=D)
            self.assertEqual((request.method, request.url.path, request_data["venue"]),
                             ("POST", "/api/sdk/trade", "sim"))
            self.assertEqual(request.content, current.wire())
            before_cash, before_position = self.balance, self.position
            self.post_count += 1
            self.position += shares if is_buy else -shares
            self.balance += -gross-fee if is_buy else gross-fee
            self.snapshot[trade_id] = (before_cash, before_position, self.balance, self.position, gross, fee)
            # History row in the authentic shape (`id`); the POST receipt
            # carries the same trade as `trade_id` (issue #102, 102-A).
            row = dict(TRADE, id=trade_id, action=order["action"],
                       shares=float(shares), cost=float(gross))
            self.trade_rows.append(row)
            self.publish_fixture()
            receipt = {k: v for k, v in row.items() if k != "id"}
            return httpx.Response(200, json=dict(
                receipt, trade_id=trade_id, success=True, dry_run=False, fill_status="filled", new_price=0.6,
                **{("shares_bought" if is_buy else "shares_sold"): float(shares)},
            ))

        return SimOrders(journal=self.journal, pin=PIN, api_key=KEY,
                         identity=lambda: self.f.payloads["/api/sdk/agents/me"],
                         permit=current, post=SimPost(transport=httpx.MockTransport(dispatch)),
                         attest=attest, limits=limits)

    @staticmethod
    def request(action, qty, number):
        return dict(venue="sim", market_id=MARKET, side="yes", action=action, dry_run=False,
                    idempotency_key=f"fixture-lifecycle-{number:04d}",
                    **{("amount" if action == "buy" else "shares"): qty})

    def open(self):
        order = self.request("buy", "2", 1)

        def observe(req, trade_id):
            balance, position, ledger = self.read_state()
            self.assertEqual((balance, position), (D("97.90"), D("4")))
            self.assertEqual([row["record_id"] for row in ledger], [trade_id])
            self.assertEqual(trade_id, "fixture-open")
            # This external binding and digest are synthetic, e.g. they do not
            # authenticate a real response or prove the provider fee schedule.
            return sha256(f"fixture-open|{PIN}|{req.key}|{trade_id}|97.90|4".encode()).hexdigest()

        adapter = self.service(order, trade_id="fixture-open", shares=D(4),
                               gross=D("2"), fee=D(".10"), attest=observe)
        result = adapter.call(**order)
        self.assertEqual((result["state"], result["reconciliation"]), ("filled", "confirmed"))
        with self.assertRaises(AmbiguousOrder):
            adapter.call(**order)
        return result

    def sell(self, *, shares, gross, fee, number, close_all, disclose_fee=True):
        trade_id = f"fixture-sell-{number}"
        order = self.request("sell", str(shares), number)
        adapter = self.service(order, trade_id=trade_id, shares=shares, gross=gross, fee=fee)

        def observe(req, observed_id):
            self.assertEqual(trade_id, observed_id)
            before_cash, before_position, _, _, g, f = self.snapshot[observed_id]
            cash, position, ledger = self.read_state()
            self.assertEqual(ledger[-1]["record_id"], observed_id)
            return CashoutObservation(PIN, POSITION_REF, observed_id, str(before_position), str(position),
                                      str(before_cash), str(cash), str(g), str(f) if disclose_fee else None)

        close = SimClose(self.f.portfolio, adapter, observe_close=observe)
        args = dict(position_ref=POSITION_REF, venue="sim", dry_run=False, close_all=close_all,
                    shares=None if close_all else str(shares), idempotency_key=order["idempotency_key"])
        return close.call(**args), close, args

    def test_open_partial_and_remaining_close_reconcile_saldo_positions_and_trades(self):
        self.assertEqual(self.read_state(), (D(100), D(0), []))
        self.open()
        partial, partial_service, partial_args = self.sell(
            shares=D(1), gross=D(".70"), fee=D(".05"), number=2, close_all=False)
        self.assertEqual((partial["state"], partial["reconciliation"]), ("filled", "confirmed"))
        self.assertEqual(self.read_state()[:2], (D("98.55"), D(3)))
        with self.assertRaises(AmbiguousOrder):
            partial_service.call(**partial_args)
        full, full_service, full_args = self.sell(
            shares=D(3), gross=D("2.40"), fee=D(".15"), number=3, close_all=True)
        self.assertEqual((full["state"], full["reconciliation"]), ("filled", "confirmed"))
        cash, position, ledger = self.read_state()
        self.assertEqual((cash, position), (D("100.80"), D(0)))
        self.assertEqual([r["record_id"] for r in ledger],
                         ["fixture-open", "fixture-sell-2", "fixture-sell-3"])
        executions = [{f["field_id"]: f["value"] for f in r["fields"]} for r in ledger]
        self.assertEqual([(r["action"], D(r["shares"]), D(r["cost"])) for r in executions],
                         [("buy", D(4), D(2)), ("sell", D(1), D(".70")), ("sell", D(3), D("2.40"))])
        # Independent fixed-value oracle for this synthetic fixture only:
        # gross 0.70+2.40-2.00=1.10, total fees 0.10+0.05+0.15=0.30, net 0.80.
        gross_pnl = sum((D(r["cost"]) for r in executions[1:]), D(0)) - D(executions[0]["cost"])
        self.assertEqual(gross_pnl, D("1.10"))
        self.assertEqual(cash-D(100), D(".80"))
        self.assertEqual(gross_pnl - (cash-D(100)), D(".30"))
        with self.assertRaises(ProviderError):
            full_service.call(**full_args)
        self.assertEqual(self.post_count, 3)

    def test_full_close_preserves_the_configured_share_cap(self):
        self.open()
        order = self.request("sell", "4", 2)
        service = self.service(order, trade_id="fixture-denied-sell", shares=D(4),
                               gross=D("2"), fee=D("0"),
                               limits=SimOrderLimits(max_sell_shares="3"))
        close = SimClose(self.f.portfolio, service)
        with self.assertRaises(ProviderError) as err:
            close.call(position_ref=POSITION_REF, venue="sim", dry_run=False,
                       close_all=True, idempotency_key=order["idempotency_key"])
        self.assertEqual(err.exception.code, "POLICY_DENIED")
        self.assertEqual(self.post_count, 1)
        self.assertEqual(self.position, D(4))

    def test_missing_fee_stays_ambiguous_and_is_not_reissued(self):
        self.open()
        result, service, args = self.sell(
            shares=D(1), gross=D(".70"), fee=D(".05"), number=2,
            close_all=False, disclose_fee=False)
        self.assertEqual((result["state"], result["reconciliation"]), ("submitted", "pending"))
        leg = result["legs"][0]
        self.assertIsNone(leg["filled_shares"])
        reopened = Journal(self.root, "fixture-lifecycle")
        self.assertEqual(reopened.operation_status(leg["leg_ref"])["status"], "AMBIGUOUS")
        with self.assertRaises(AmbiguousOrder):
            service.call(**args)
        self.assertEqual(self.post_count, 2)
