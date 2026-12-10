"""Offline fixture for post-timeout reconciliation; not a production attestor."""
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from pr07_portfolio_runtime_test import Fixture, PIN, TRADE
from simmer_master.execution.sim_order import Order
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal, JournalDenied

WINDOW = {"since": "2025-12-31T23:59:00Z", "until": "2026-01-01T00:01:00Z"}
REQUEST = {"market_id": TRADE["market_id"], "action": "sell", "side": TRADE["side"],
           "venue": "sim", "dry_run": False, "idempotency_key": "fixture-original-0001",
           "shares": "2.25"}


@dataclass(frozen=True)
class SyntheticTrustedLink:
    operation: str
    intent_digest: str
    agent: str
    trade_id: str


def fixture_oracle(link, *, operation, intent_digest, agent, request, ledger):
    # The link is a separately provisioned synthetic trust input, never a field
    # read from the ledger. This condition is not a provider/authentication claim.
    if not isinstance(link, SyntheticTrustedLink):
        return None
    if (link.operation, link.intent_digest, link.agent) != (operation, intent_digest, agent):
        return None
    if ledger["schema_id"] != "sdk-sim-agent-trades.safe-v1" or ledger["page"]["truncated"]:
        return None
    matches = [row for row in ledger["records"] if row["record_id"] == link.trade_id]
    if len(matches) != 1:
        return None
    row, = matches
    f = {entry["field_id"]: entry["value"] for entry in row["fields"]}
    if (f.get("market_id"), f.get("action"), f.get("side"), f.get("shares")) != (
        request["market_id"], request["action"], request["side"], request["shares"]
    ):
        return None
    payload = ["synthetic-ledger-reconciliation-v1", operation, intent_digest, agent, row]
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


class SimLedgerReconciliationOracle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.journal = Journal(self.root, "fixture-ledger-reconcile", create=True)
        self.intent = sha256(Order.parse(REQUEST).wire()).hexdigest()
        self.op = self.journal.prepare(REQUEST["idempotency_key"], self.intent, venue="sim")
        self.assertTrue(self.journal.claim_sim_attempt(self.op, self.intent))
        self.journal = Journal(self.root, "fixture-ledger-reconcile")
        self.fixture = Fixture()
        self.link = SyntheticTrustedLink(self.op, self.intent, PIN, TRADE["trade_id"])

    def read(self, rows, total=None):
        self.fixture.payloads["/api/sdk/trades"] = {"trades": rows, "total_count": len(rows) if total is None else total}
        result = self.fixture.portfolio.trades(venue="sim", page_size=2, **WINDOW)
        self.assertEqual(self.fixture.calls[-1][0], "/api/sdk/trades")
        self.assertEqual(self.fixture.calls[-1][1]["venue"], ["sim"])
        return result

    def assess(self, view, link=None):
        return fixture_oracle(link, operation=self.op, intent_digest=self.intent, agent=PIN,
                              request=REQUEST, ledger=view)

    def test_external_row_and_incomplete_read_do_not_resolve_uncertain_dispatch(self):
        cases = [
            ("empty", self.read([]), self.link),
            ("single-external-match-no-link", self.read([TRADE]), None),
            ("two-lookalike-rows-no-link", self.read([TRADE, dict(TRADE, trade_id="other-fill")]), None),
            ("truncated-even-with-link", self.read([TRADE], total=2), self.link),
            ("wrong-intent", self.read([TRADE]), replace(self.link, intent_digest="0"*64)),
            ("wrong-operation", self.read([TRADE]), replace(self.link, operation="another-op")),
            ("wrong-agent-link", self.read([TRADE]), replace(self.link, agent="other-agent")),
            ("wrong-trade-link", self.read([TRADE]), replace(self.link, trade_id="other-fill")),
            ("linked-id-wrong-trade-fields", self.read([dict(TRADE, shares=3)]), self.link),
        ]
        for label, view, link in cases:
            with self.subTest(label=label):
                self.assertIsNone(self.assess(view, link))
                self.assertEqual(self.journal.operation_status(self.op)["status"], "AMBIGUOUS")
                self.assertFalse(self.journal.claim_sim_attempt(self.op, self.intent))

    def test_cross_scope_and_wrong_venue_fail_before_any_confirmation(self):
        for row in (dict(TRADE, agent_id="other-agent"), dict(TRADE, venue="polymarket")):
            with self.subTest(venue=row["venue"], agent=row["agent_id"]):
                with self.assertRaises(ProviderError) as raised:
                    self.read([row])
                self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")
                self.assertEqual(self.journal.operation_status(self.op)["status"], "AMBIGUOUS")

    def test_explicit_synthetic_binding_is_required_and_only_resolves_once(self):
        view = self.read([TRADE, dict(TRADE, trade_id="other-fill")])
        self.assertIsNone(self.assess(view))
        digest = self.assess(view, self.link)
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        self.journal.reconcile(self.op, verdict="CONFIRMED", observation_hash=digest)
        reopened = Journal(self.root, "fixture-ledger-reconcile")
        self.assertEqual(reopened.operation_status(self.op), {
            "status": "CONFIRMED", "checkpoint": 2, "resolution": "RETURN_RECORDED_RESULT",
        })
        self.assertFalse(reopened.claim_sim_attempt(self.op, self.intent))
        with reopened.connect(write=False) as db:
            count_before = db.execute("SELECT COUNT(*) FROM operation_events").fetchone()[0]
        reopened.reconcile(self.op, verdict="CONFIRMED", observation_hash=digest)
        with reopened.connect(write=False) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM operation_events").fetchone()[0], count_before)
        other_digest = "0"*64 if digest != "0"*64 else "1"*64
        with self.assertRaises(JournalDenied):
            reopened.reconcile(self.op, verdict="CONFIRMED", observation_hash=other_digest)
