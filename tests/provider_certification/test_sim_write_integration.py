"""SIM_WRITE runner against the REAL repository write path, provider mocked.

Uses the actual SimOrders / ProviderSimPost / Journal / AutomationKillSwitch /
receipt ``ref`` with both preflight GETs and the trade POST served by an
``httpx.MockTransport``. Skipped unless the checked-out code carries PR #99's
controls (LIVE hard block + local kill switch).
"""
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from simmer_master.execution import sim_order

from provider_certification.cert_read_only import Context
from provider_certification.cert_sim_write import run_sim_write
from provider_certification.evidence import EvidenceLog
from provider_certification.fakes import KEY, MARKET, PIN, FakeReads, World
from provider_certification.provider import ReadOnlyProvider
from provider_certification.safety import Pacer, Redactor, SimWriteAuthorization

HAS_PR99 = hasattr(sim_order, "_require_live_disabled")
NOW = datetime.now(timezone.utc)


def receipt(world, request):
    wire = json.loads(request.content)
    args = {"market_id": wire["market_id"], "side": wire["side"], "action": wire["action"],
            "venue": wire["venue"], "dry_run": wire["dry_run"], "idempotency_key": wire["idempotency_key"]}
    quantity = "amount" if wire["action"] == "buy" else "shares"
    args[quantity] = str(Decimal(str(wire[quantity])))
    trade_id = world.execute(args)
    row = world.trades[-1]
    body = {"success": True, "trade_id": trade_id, "market_id": wire["market_id"], "side": wire["side"],
            "action": wire["action"], "venue": "sim", "dry_run": False, "new_price": 0.5, "fill_status": "filled"}
    if wire["action"] == "buy":
        body.update(shares_bought=float(row["shares"]), cost=wire["amount"])
    else:
        body.update(shares_sold=wire["shares"])
    return httpx.Response(200, json=body)


@unittest.skipUnless(HAS_PR99, "needs PR #99 (LIVE hard block + local kill switch) in the checked-out code")
class RealWritePathTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.world = World()
        self.log = EvidenceLog(self.root / "evidence", redactor=Redactor([KEY]), meta={"mode": "sim-write"})
        self.ctx = Context(provider=ReadOnlyProvider(KEY, transport=self.world.transport()),
                           reads=FakeReads(self.world), pin=PIN, api_key=KEY, log=self.log,
                           identity=lambda: self.world.identity)
        expires = datetime.fromtimestamp(NOW.timestamp() + 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.auth = SimWriteAuthorization.parse(json.dumps({
            "schema_version": "1", "run_id": "run-integration-01", "agent_id": PIN, "market_id": MARKET,
            "side": "yes", "buy_amount_sim": "1.5", "max_buys": 3, "expires_at": expires,
            "cases": ["SW-KILL-01", "SW-LIFE-01", "SW-KILL-02", "SW-PAUSE-01", "SW-IDEM-01", "SW-LIFE-02",
                      "SW-LIFE-03", "SW-RECON-01", "SW-RECON-02", "SW-FREE-01"]}))
        clock = [0.0]
        self.pacer = Pacer(clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))

    def run_real(self):
        posts = []

        def post(request):
            posts.append(json.loads(request.content))
            return receipt(self.world, request)

        with patch("httpx.HTTPTransport", return_value=self.world.transport()), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(post)):
            results = run_sim_write(self.ctx, self.auth, journal_dir=self.root / "journal",
                                    kill_switch_path=self.root / "switch" / "state.json", pacer=self.pacer)
        return results, posts

    def test_full_lifecycle_through_the_repository_write_path(self):
        results, posts = self.run_real()
        for case_id in self.auth.cases:
            self.assertEqual(results[case_id], "PASS", case_id)
        self.assertEqual([(p["action"], p["venue"], p["dry_run"]) for p in posts],
                         [("buy", "sim", False), ("sell", "sim", False), ("sell", "sim", False)])

    def test_a_429_on_any_real_get_is_never_free(self):
        """#256 R1 A1: the product's preflight and the suite's own client, as they really refuse."""
        self.run_real()
        transport, total, stopped = World.transport, len(self.world.gets), 0
        for limited in range(1, total + 1):
            with self.subTest(get=limited):
                self.setUp()
                handle = transport(self.world).handle_request

                def answer(request, handle=handle, world=self.world, limited=limited):
                    response = handle(request)
                    return httpx.Response(429) if len(world.gets) == limited else response
                served = httpx.MockTransport(answer)
                self.ctx.provider._transport = served
                with patch.object(self.world, "transport", return_value=served):
                    results, posts = self.run_real()
                if results.get("SW-FREE-01") == "BLOCKED":  # refused by the gate, before the run
                    stopped += 1
                    self.assertEqual(posts, [])
                else:
                    self.assertEqual(results.get("SW-FREE-01"), "FAIL")
        self.assertTrue(0 < stopped < total / 3)

    def test_an_uncertain_order_says_why(self):
        """D14: the authentic run of 28/12 could not tell a timeout from an answer that was not understood."""
        def slow(request):
            receipt(self.world, request)  # executed, but the answer never comes
            raise httpx.ReadTimeout("private text", request=request)

        def odd(request):
            answer = receipt(self.world, request)
            return httpx.Response(200, json=json.loads(answer.content) | {"new_price": "private text"})
        for post, cause in ((slow, "TIMEOUT"), (odd, "BLOCKED_PROVIDER_CONTRACT:new_price")):
            with self.subTest(cause):
                self.setUp()
                with patch("httpx.HTTPTransport", return_value=self.world.transport()), \
                     patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(post)):
                    results = run_sim_write(self.ctx, self.auth, journal_dir=self.root / "journal",
                                            kill_switch_path=self.root / "switch" / "state.json", pacer=self.pacer)
                lines = (self.root / "evidence" / "evidence.jsonl").read_text()
                row = next(json.loads(line) for line in lines.splitlines() if json.loads(line)["case_id"] == "SW-LIFE-01")
                self.assertEqual((results["SW-LIFE-01"], row["evidence"]["cause"], len(row["evidence"]["new_trades"])), ("BLOCKED", cause, 1))
                self.assertNotIn("private text", lines)

    def test_live_flag_on_blocks_the_real_path_before_any_post(self):
        self.world.settings["sdk_real_trading_enabled"] = True
        results, posts = self.run_real()
        self.assertEqual(posts, [])
        self.assertTrue(all(results[c] == "BLOCKED" for c in self.auth.cases))

    def test_broken_local_guard_with_a_lost_repeat_is_a_fail(self):
        """Real write path, local duplicate guard broken: the repeated BUY leaves the
        process and fails with a connection error (AMBIGUOUS_COMMIT, no status,
        history unchanged). Only the trade-POST count can tell, so it must say 1."""
        from simmer_master.storage.journal import Journal
        original_claim = Journal.claim_sim_attempt

        def broken_claim(journal, op, attempt_hash, **kw):
            return original_claim(journal, op, attempt_hash, **kw) or True
        posts = []

        def post(request):
            posts.append(json.loads(request.content)["action"])
            if len(posts) == 2:
                raise httpx.ConnectError("connection lost")
            return receipt(self.world, request)

        mock_transport = httpx.MockTransport(post)
        with patch("httpx.HTTPTransport", return_value=self.world.transport()), \
             patch("httpx.AsyncHTTPTransport", return_value=mock_transport) as patched, \
             patch.object(Journal, "sim_intent_checkpoint", return_value=(0, "PREPARED")), \
             patch.object(Journal, "claim_sim_attempt", broken_claim):
            results = run_sim_write(self.ctx, self.auth, journal_dir=self.root / "journal",
                                    kill_switch_path=self.root / "switch" / "state.json", pacer=self.pacer)
            self.assertIs(httpx.AsyncHTTPTransport, patched)  # the counter restored the module
        self.assertEqual(results["SW-LIFE-01"], "PASS")
        self.assertEqual(results["SW-IDEM-01"], "FAIL")
        self.assertEqual(posts, ["buy", "buy"])  # stopped: no SELL after the failed case
        entry = [json.loads(line) for line in (self.root / "evidence" / "evidence.jsonl").read_text().splitlines()
                 if json.loads(line)["case_id"] == "SW-IDEM-01"][0]
        self.assertEqual((entry["evidence"]["code"], entry["evidence"]["provider_status"],
                          entry["evidence"]["history_unchanged"], entry["evidence"]["trade_posts_built"]),
                         ("AMBIGUOUS_COMMIT", None, True, 1))

    def test_trade_post_counter_counts_and_always_restores(self):
        from provider_certification.cert_sim_write import _count_trade_posts
        original = httpx.AsyncHTTPTransport
        with _count_trade_posts(httpx) as count:
            httpx.AsyncHTTPTransport(retries=0)
            httpx.AsyncHTTPTransport(retries=0)
        self.assertEqual(count[0], 2)
        self.assertIs(httpx.AsyncHTTPTransport, original)
        with self.assertRaises(RuntimeError):
            with _count_trade_posts(httpx):
                raise RuntimeError("boom")
        self.assertIs(httpx.AsyncHTTPTransport, original)

    def test_idempotency_is_per_order_intent_not_per_market(self):
        """Issue #101: two intents with identical market/side/amount but distinct keys
        are two orders (no false duplicate); only the reuse of one key is refused."""
        from simmer_master.execution.sim_kill_switch import AutomationKillSwitch
        from simmer_master.rest_reads import ProviderError
        from simmer_master.storage.journal import Journal
        (self.root / "journal-101").mkdir(mode=0o700)
        journal = Journal(self.root / "journal-101", PIN, create=True)
        switch = AutomationKillSwitch(self.root / "switch-101" / "state.json")
        posts = []

        def post(request):
            posts.append(json.loads(request.content)["idempotency_key"])
            return receipt(self.world, request)

        def order(key):
            args = {"market_id": MARKET, "side": "yes", "action": "buy", "venue": "sim", "dry_run": False,
                    "amount": "1.5", "idempotency_key": key}
            orders = sim_order.SimOrders(journal=journal, pin=PIN, api_key=KEY,
                                         identity=lambda: self.world.identity, permit=sim_order.Order.parse(args),
                                         post=sim_order.ProviderSimPost(), kill_switch=switch)
            return orders.call(**args)

        with patch("httpx.HTTPTransport", return_value=self.world.transport()), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(post)):
            first = order("strategy-a-intent-1")
            second = order("strategy-b-intent-1")
            with self.assertRaises(ProviderError):
                order("strategy-a-intent-1")
        # The wire key is derived from the local intent key: two POSTs, two distinct keys, no third.
        self.assertEqual(len(posts), 2)
        self.assertEqual(len(set(posts)), 2)
        self.assertNotEqual(first["receipt_ref"], second["receipt_ref"])
        self.assertEqual(len([t for t in self.world.trades if t["market_id"] == MARKET]), 2)


if __name__ == "__main__":
    unittest.main()
