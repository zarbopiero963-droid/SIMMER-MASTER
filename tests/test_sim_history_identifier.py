"""102-A: identifier of the SIM trade history rows (issue #102).

The acquired OpenAPI does not type the response of GET /api/sdk/trades
(DOCS_UNVERIFIED). The authentic READ_ONLY certification of 17/12 observed rows
whose identifier is `id`, with no `trade_id`. These tests pin that shape with
synthetic values only: no private data, no authentic identifiers.
"""
import unittest

from pr07_portfolio_runtime_test import Fixture, PIN
from simmer_master.portfolio import ProviderError

# Exactly the key set observed in the authentic rows (issue #102); every value
# is synthetic.
AUTHENTIC_ROW = {
    "action": "buy", "agent_id": PIN, "agent_name": "fixture-agent-name", "avg_price": 0.5,
    "cost": 1.25, "created_at": "2026-01-01T00:00:00Z", "failure_category": None,
    "failure_reason": None, "id": "00000000-0000-4000-8000-000000000001",
    "market_id": "00000000-0000-4000-8000-0000000000aa", "market_question": "Fixture question?",
    "market_source": "polymarket", "price_after": 0.51, "price_before": 0.5,
    "reasoning": "fixture", "shares": 2.5, "side": "yes", "signal_data": None,
    "skill_slug": None, "source": "sdk", "status": "filled", "venue": "sim",
}


class SimHistoryIdentifier(unittest.TestCase):
    def read(self, rows, total=None):
        f = Fixture()
        f.payloads["/api/sdk/trades"] = {"trades": rows,
                                         "total_count": len(rows) if total is None else total}
        return f.portfolio.trades(venue="sim", page_size=50)

    def refused(self, rows):
        with self.assertRaises(ProviderError) as raised:
            self.read(rows)
        self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_authentic_shape_is_read_with_id_as_record_identifier(self):
        second = dict(AUTHENTIC_ROW, id="00000000-0000-4000-8000-000000000002", action="sell")
        result = self.read([AUTHENTIC_ROW, second])
        self.assertEqual([r["record_id"] for r in result["records"]],
                         [AUTHENTIC_ROW["id"], second["id"]])
        fields = {f["field_id"]: f["value"] for f in result["records"][0]["fields"]}
        self.assertEqual((fields["market_id"], fields["side"], fields["action"], fields["shares"]),
                         (AUTHENTIC_ROW["market_id"], "yes", "buy", "2.5"))
        # Fields outside the projection never reach the client.
        for private in ("fixture-agent-name", "Fixture question?"):
            self.assertNotIn(private, str(result))

    def test_missing_identifier_is_refused(self):
        row = dict(AUTHENTIC_ROW)
        del row["id"]
        self.refused([row])
        for value in (None, "", 7, "a b"):
            with self.subTest(id=value):
                self.refused([dict(AUTHENTIC_ROW, id=value)])

    def test_legacy_trade_id_alone_is_not_the_history_contract(self):
        # `trade_id` belongs to the POST receipt; without `id` the row is not
        # in the authentic history shape and is refused, not guessed.
        row = dict(AUTHENTIC_ROW, trade_id=AUTHENTIC_ROW["id"])
        del row["id"]
        self.refused([row])

    def test_two_different_identifiers_are_ambiguous_and_refused(self):
        for value in ("00000000-0000-4000-8000-000000000009", None, ""):
            with self.subTest(trade_id=value):
                self.refused([dict(AUTHENTIC_ROW, trade_id=value)])

    def test_equal_identifiers_are_one_trade(self):
        result = self.read([dict(AUTHENTIC_ROW, trade_id=AUTHENTIC_ROW["id"])])
        self.assertEqual([r["record_id"] for r in result["records"]], [AUTHENTIC_ROW["id"]])

    def test_duplicate_identifier_in_one_page_is_refused(self):
        self.refused([AUTHENTIC_ROW, dict(AUTHENTIC_ROW, action="sell")])

    def test_other_scope_checks_still_apply_to_the_authentic_shape(self):
        for changes in ({"agent_id": "other-agent"}, {"venue": "polymarket"},
                        {"side": "maybe"}, {"action": "hold"}):
            with self.subTest(changes=changes):
                self.refused([dict(AUTHENTIC_ROW, **changes)])


if __name__ == "__main__":
    unittest.main()
