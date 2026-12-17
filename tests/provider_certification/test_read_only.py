import json

import httpx
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import simmer_master.execution as execution_pkg

from provider_certification import cert_read_only
from provider_certification.cert_read_only import Context, run_read_only
from provider_certification.catalog import READ_ONLY_IDS
from provider_certification.cert_interfaces import certify_interfaces
from simmer_master.credentials import SimmerCredentials
from provider_certification.evidence import EvidenceLog
from provider_certification.fakes import KEY, PIN, FakeReads, World
from provider_certification.provider import ReadOnlyProvider
from provider_certification.safety import Redactor


class ReadOnlyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name) / "evidence"
        self.world = World()
        self.log = EvidenceLog(self.out, redactor=Redactor([KEY]), meta={"mode": "read-only"})
        self.ctx = Context(provider=ReadOnlyProvider(KEY, transport=self.world.transport()),
                           reads=FakeReads(self.world), pin=PIN, api_key=KEY, log=self.log)
        preflight = patch.object(cert_read_only, "_repo_preflight",
                                 lambda ctx: ctx.log.record("RO-ISO-04", "NOT_RUN", note="patched offline"))
        preflight.start()
        self.addCleanup(preflight.stop)

    def evidence(self):
        return [json.loads(line) for line in (self.out / "evidence.jsonl").read_text().splitlines()]

    def test_full_read_only_pass_on_a_consistent_account(self):
        run_read_only(self.ctx)
        # The interface parity (RO-PAR-03 SDK, RO-PAR-04 MCP) is a separate step;
        # without --sdk-python / --mcp-server both are NOT_RUN, never PASS.
        results = certify_interfaces(self.ctx, credentials=SimmerCredentials(KEY, PIN))
        for case_id in ("RO-ISO-01", "RO-ISO-02", "RO-ISO-03", "RO-PAR-01", "RO-PAR-02", "RO-HIST-01",
                        "RO-HIST-02", "RO-RECON-01", "RO-FREE-01", "RO-FREE-02"):
            self.assertEqual(results[case_id], "PASS", case_id)
        self.assertEqual(results["RO-HIST-03"], "NOT_VERIFIABLE")
        self.assertEqual((results["RO-PAR-03"], results["RO-PAR-04"]), ("NOT_RUN", "NOT_RUN"))
        self.assertEqual(set(results), set(READ_ONLY_IDS))
        self.assertTrue(all(path.startswith("/api/sdk/") for path in self.world.gets))
        self.assertEqual(self.world.posts, [])

    def test_live_flag_true_fails_the_gate_and_blocks_everything_else(self):
        self.world.settings["sdk_real_trading_enabled"] = True
        results = run_read_only(self.ctx)
        self.assertEqual(results["RO-ISO-01"], "FAIL")
        for case_id in READ_ONLY_IDS:
            if case_id not in ("RO-ISO-01", "RO-ISO-02", "RO-ISO-03"):
                self.assertEqual(results[case_id], "BLOCKED", case_id)
        self.assertNotIn("/api/sdk/portfolio", self.world.gets)

    def test_suspended_agent_and_unreadable_settings(self):
        self.world.identity = {"agent_id": PIN, "real_trading_enabled": False, "status": "suspended"}
        self.world.status_override["/api/sdk/settings"] = 503
        results = run_read_only(self.ctx)
        self.assertEqual((results["RO-ISO-01"], results["RO-ISO-03"]), ("BLOCKED", "FAIL"))
        self.assertEqual(results["RO-PAR-01"], "BLOCKED")

    def test_parity_mismatch_is_a_fail_not_a_pass(self):
        reads = FakeReads(self.world)
        original = reads.portfolio
        reads.portfolio = lambda venue: {**original(venue=venue),
                                         "sim": {**original(venue=venue)["sim"], "balance": "999"}}
        self.ctx.reads = reads
        self.assertEqual(run_read_only(self.ctx)["RO-PAR-01"], "FAIL")

    def test_short_history_is_not_verifiable(self):
        self.world.trades = self.world.trades[:2]
        self.assertEqual(run_read_only(self.ctx)["RO-HIST-02"], "NOT_VERIFIABLE")

    def test_position_without_trades_is_reported(self):
        self.world.trades = []
        self.assertEqual(run_read_only(self.ctx)["RO-RECON-01"], "FAIL")

    def test_free_plan_needs_observed_rate_limit_headers(self):
        inner = self.world.transport()

        def handle(request):
            response = inner.handle_request(request)
            del response.headers["X-RateLimit-Remaining"]
            return response
        self.ctx.provider = ReadOnlyProvider(KEY, transport=httpx.MockTransport(handle))
        self.assertEqual(run_read_only(self.ctx)["RO-FREE-01"], "NOT_VERIFIABLE")

    def test_free_plan_rate_limited_is_a_fail(self):
        self.world.status_override["/api/sdk/trades"] = 429
        self.assertEqual(run_read_only(self.ctx)["RO-FREE-01"], "FAIL")

    def raw_trades(self, mutate):
        original = self.ctx.provider.document

        def document(path, query=None):
            doc = original(path, query)
            if path == "/api/sdk/trades":
                mutate(doc["trades"])
            return doc
        self.ctx.provider.document = document

    def test_history_scope_checks_the_raw_rows(self):
        for name, mutate in (("foreign agent", lambda rows: rows[0].__setitem__("agent_id", "someone-else")),
                             ("real venue", lambda rows: rows[0].__setitem__("venue", "polymarket")),
                             ("duplicate id", lambda rows: rows[1].__setitem__("id", rows[0]["id"])),
                             ("extra row", lambda rows: rows.append(dict(rows[0], id="extra")))):
            with self.subTest(name):
                self.setUp()
                self.raw_trades(mutate)
                self.assertEqual(run_read_only(self.ctx)["RO-HIST-01"], "FAIL")

    def test_empty_history_scope_is_not_verifiable(self):
        self.world.trades = []
        self.assertEqual(run_read_only(self.ctx)["RO-HIST-01"], "NOT_VERIFIABLE")

    def test_evidence_is_private_and_redacted(self):
        run_read_only(self.ctx)
        text = (self.out / "evidence.jsonl").read_text()
        self.assertNotIn(KEY, text)
        self.assertNotIn("ab" * 20, text)
        self.assertEqual((self.out / "evidence.jsonl").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)
        summary = self.log.summary(READ_ONLY_IDS)
        self.assertEqual(sum(summary["counts"].values()), len(READ_ONLY_IDS))
        self.assertNotIn(KEY, (self.out / "REPORT.md").read_text())


class RepositoryPreflightCaseTests(unittest.TestCase):
    def run_case(self, module):
        log = Mock()
        ctx = SimpleNamespace(pin=PIN, api_key=KEY, log=log)
        with patch.object(execution_pkg, "sim_order", module, create=True):
            cert_read_only._repo_preflight(ctx)
        return log.record.call_args

    def test_blocked_without_the_live_hard_block(self):
        call = self.run_case(SimpleNamespace())
        self.assertEqual(call.args, ("RO-ISO-04", "BLOCKED"))
        self.assertIn("PR #99", call.kwargs["note"])

    def test_pass_and_fail_with_the_live_hard_block(self):
        verify = Mock()
        call = self.run_case(SimpleNamespace(_require_live_disabled=Mock(), _verify_provider_sim_scope=verify))
        self.assertEqual(call.args, ("RO-ISO-04", "PASS"))
        verify.assert_called_once_with(PIN, KEY)

        class Denied(Exception):
            code = "BLOCKED_AUTHORIZATION"
        call = self.run_case(SimpleNamespace(_require_live_disabled=Mock(),
                                             _verify_provider_sim_scope=Mock(side_effect=Denied())))
        self.assertEqual(call.args, ("RO-ISO-04", "FAIL"))


if __name__ == "__main__":
    unittest.main()
