"""Unified notebook tests against fixtures: no credentials or provider requests."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "labs" / "colab" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


u = load("unified_lab")
generator = load("build_unified_lab")
KEY, PIN = "fixture-secret", "fixture-agent"


def notebook():
    return json.loads(generator.OUT.read_bytes())


def fixture_config():
    ns = {}
    with patch("builtins.print"):
        exec(compile("".join(notebook()["cells"][1]["source"]), "notebook", "exec"), ns)
    return ns["CONFIG"]


class MockHTTP:
    def __init__(self, fail_at=None, code=429, identity=PIN, full=True, invalid_venue=False):
        self.calls = []
        self.fail_at, self.code, self.identity = fail_at, code, identity
        self.full, self.invalid_venue = full, invalid_venue

    def open(self, request, timeout):
        parsed = urlsplit(request.full_url)
        self.calls.append(request)
        if self.fail_at == len(self.calls):
            raise HTTPError(request.full_url, self.code, KEY, {"Retry-After": "75"}, None)
        if parsed.path == u.IDENTITY:
            body = {"agent_id": self.identity, "real_trading_enabled": True, "secret": KEY,
                    "name":"fixture","status":"active","balance":0,"sim_pnl":0,"total_pnl":0,
                    "total_pnl_percent":0,"trades_count":0,"win_count":0,"loss_count":0,
                    "claimed":True,"created_at":"2026-01-01T00:00:00Z"}
        elif parsed.path == u.SKILLS:
            body = {"skills": [], "total": 0}
        elif parsed.path == "/api/leaderboard/kalshi":
            body = {"venue": "kalshi" if not self.invalid_venue else "polymarket",
                    "trader_type": "agent", "entries": [], "total_count": 0}
        elif parsed.path == u.CATALOG or parsed.path.endswith("/importable"):
            body = {"markets": [{}] * (1 if self.full else 0)}
        else:
            body = {}
        response = io.BytesIO(json.dumps(body).encode())
        response.status = 200
        return response


class UnifiedLabTests(unittest.TestCase):
    def setUp(self):
        self.config = fixture_config()
        # Existing safety tests exercise every branch without inherited results.
        self.config.pop("history_3")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "checkpoint.json"

    def run_lab(self, mock=None, **kwargs):
        return u.run(self.config, KEY, PIN, self.path, opener=mock or MockHTTP(), **kwargs)

    def test_inert_notebook_is_reproducible_and_prior_evidence_separate(self):
        self.assertEqual(generator.OUT.read_text(), generator.make())
        cells = notebook()["cells"]
        self.assertGreaterEqual(len(cells), 4)
        with patch("builtins.print") as log, patch("urllib.request.build_opener",
                                                   side_effect=AssertionError("unexpected network")):
            exec(compile("".join(cells[1]["source"]), "notebook", "exec"), {})
        self.assertIn("Nessuna chiamata", log.call_args.args[0])
        report = self.run_lab()
        self.assertEqual(sum(report["status_counts"].values()), 88)
        self.assertEqual(sum(r["historical_observation"] is not None for r in report["operations"]), 11)
        self.assertEqual(report["lanes"]["HRM"], "NOT_PROMOTED_BY_THIS_REPORT")
        auth = next(r for r in report["operations"] if r["path_template"] == u.IDENTITY)
        self.assertEqual(auth["status"], "PASS")
        self.assertEqual(len([r for r in self.config["review"] if r["prior_block_reason"]]),60)
        self.assertTrue(all(r["plan_evidence"] == "NO_PLAN_DENIAL_ESTABLISHED" for r in self.config["review"]))
        self.assertFalse(report["live_enabled"] or report["sim_mutations_enabled"])
        output = json.dumps(report)
        self.assertNotIn(KEY, output)
        self.assertNotIn(PIN, output)
        self.assertNotIn(KEY, self.path.read_text())
        self.assertNotIn(PIN, self.path.read_text())

    def test_only_fixed_gets_public_routes_no_key_and_bounded_pagination(self):
        mock = MockHTTP()
        report = self.run_lab(mock, paginate=True)
        self.assertEqual(len(mock.calls), 11)
        self.assertLessEqual(len(mock.calls), u.MAX_REQUESTS)
        self.assertEqual(report["attempts_this_run_including_gate"], len(mock.calls))
        self.assertTrue(all(x.method == "GET" and x.data is None for x in mock.calls))
        self.assertTrue(all(urlsplit(x.full_url).netloc == "api.simmer.markets" for x in mock.calls))
        markets = [x.full_url for x in mock.calls if urlsplit(x.full_url).path == u.CATALOG]
        self.assertEqual(len(markets), 2)
        self.assertTrue(markets[0].endswith("offset=0"))
        self.assertTrue(markets[1].endswith("offset=1"))
        self.assertIsNone(next(x for x in mock.calls if urlsplit(x.full_url).path == u.SKILLS).get_header("Authorization"))
        self.assertEqual(report["status_counts"]["PASS"], 2)
        self.assertEqual(self.run_lab(paginate=True)["attempts_this_run_including_gate"], 0)

    def test_short_page_does_not_fetch_second(self):
        mock = MockHTTP(full=False)
        self.run_lab(mock, paginate=True)
        self.assertFalse(any("offset=1" in x.full_url for x in mock.calls))

    def test_rate_limit_is_checkpointed_and_skips_completed_calls(self):
        stopped = MockHTTP(fail_at=3)
        r = self.run_lab(stopped, clock=lambda: 1000)
        self.assertEqual(r["resume_not_before_utc_epoch"], 1076)
        self.assertEqual(len(stopped.calls), 3)
        pause = MockHTTP()
        self.assertEqual(self.run_lab(pause, clock=lambda: 1020)["identity_gate"], "PAUSED_RATE_LIMIT")
        self.assertEqual(len(pause.calls), 0)
        next_run = MockHTTP()
        self.run_lab(next_run, clock=lambda: 1076)
        self.assertFalse(any("category=analytics" in x.full_url for x in next_run.calls
                             if urlsplit(x.full_url).path == u.SKILLS))

    def test_checkpoint_round_trip_and_tamper_are_rejected(self):
        self.run_lab()
        raw = self.path.read_bytes()
        new = self.path.with_name("new.json")
        mock = MockHTTP()
        u.run(self.config, KEY, PIN, new, restore=raw, opener=mock)
        self.assertEqual(len(mock.calls), 0)
        for key, pin, saved in ((KEY, "different-agent", raw), ("other-secret", PIN, raw),
                                (KEY, PIN, raw.replace(b"steps", b"sneak"))):
            with self.assertRaises(ValueError):
                u.run(self.config, key, pin, self.path.with_name("manual.json"), restore=saved, opener=mock)
        self.assertEqual(len(mock.calls), 0)

    def test_bad_identity_and_historic_venue_not_replayed(self):
        self.assertEqual(self.run_lab(MockHTTP(identity="wrong"))["attempts_this_run_including_gate"], 1)
        r = self.run_lab(MockHTTP(invalid_venue=True))
        history = next(x for x in r["operations"] if x["path_template"] == "/api/leaderboard/{venue}")
        self.assertEqual(history["status"], "PASS")
        self.assertEqual(history["samples"], [])

    def test_payment_rejection_cannot_trigger_retry_in_later_batches(self):
        for fail_at in (1, 3):
            with self.subTest(fail_at=fail_at):
                self.path = self.path.with_name(f"payment-{fail_at}.json")
                self.assertEqual(self.run_lab(MockHTTP(fail_at=fail_at, code=402))["identity_gate"],
                                 "BLOCKED_PAYMENT_NO_RETRY")
                mock = MockHTTP()
                self.assertEqual(self.run_lab(mock)["attempts_this_run_including_gate"], 0)
                self.assertEqual(mock.calls, [])

    def test_network_diagnostics_and_single_transient_retry(self):
        for exc, verdict in ((TimeoutError(), "TIMEOUT"), (socket.gaierror(), "DNS_ERROR"),
                             (ssl.SSLCertVerificationError(), "TLS_CERTIFICATE_ERROR"),
                             (ssl.SSLError(), "TLS_ERROR"), (ConnectionResetError(), "NETWORK_ERROR")):
            self.assertEqual(u.network_error(URLError(exc)), verdict)
        mock = MockHTTP(fail_at=2, code=503)
        report = self.run_lab(mock, paginate=False, sleep=lambda _:None)
        calls = next(x for x in report["operations"] if x["path_template"] == u.SKILLS)["samples"]
        self.assertEqual(calls[0]["attempts"], 2)
        self.assertEqual([x["http_status"] for x in calls[0]["attempt_diagnostics"]], [503,200])
        self.assertLessEqual(len(mock.calls), u.MAX_REQUESTS)

    def test_short_rate_limit_resumes_same_session(self):
        class R(MockHTTP):
            def open(self, request, timeout):
                if len(self.calls) == 1:
                    self.calls.append(request)
                    raise HTTPError(request.full_url,429,"",{"Retry-After":"2"},None)
                return super().open(request,timeout)
        r = R()
        now = [1000]
        self.run_lab(r,clock=lambda:now[0],sleep=lambda seconds:now.__setitem__(0,now[0]+seconds))
        self.assertEqual(now[0],1003)
        self.assertEqual(r.calls[1].full_url,r.calls[2].full_url)

    def test_scoped_sample_gets_validate_history_and_do_not_leak_public_ids(self):
        market = "53d3eb99-b223-400f-a2ec-b4fa2630b552"

        class R(MockHTTP):
            def open(self, request, timeout):
                path = urlsplit(request.full_url).path
                if path == u.CATALOG or path.startswith(u.CATALOG + "/" + market):
                    self.calls.append(request)
                    if path == u.CATALOG:
                        body = {"markets": [{"id": market}]}
                    elif path.endswith("/history"):
                        body = {"market_id": market, "interval_minutes": 15, "points": []}
                    else:
                        # Deliberately incomplete provider detail; must not earn a PASS.
                        body = {"agent_id": PIN, "market": {"id": market}}
                    response = io.BytesIO(json.dumps(body).encode())
                    response.status = 200
                    return response
                return super().open(request, timeout)

        r = self.run_lab(R())
        rows = {x["path_template"]:x for x in r["operations"] if x["method"] == "GET"}
        self.assertEqual(rows[u.CATALOG+"/{market_id}/history"]["status"],"PASS")
        self.assertEqual(rows[u.CATALOG+"/{market_id}"]["status"],"FAIL")
        self.assertNotIn(market, json.dumps(r))

    def test_review_csv_is_reproducible(self):
        self.assertEqual(generator.REVIEW.read_text(), generator.make(csv_output=True))


    def test_round_three_phase_entry_is_zero_network_and_no_secrets(self):
        env = {}
        cell = notebook()["cells"][1]
        with patch("builtins.print"):
            exec(compile("".join(cell["source"]), "notebook", "exec"), env)
        got = []
        env["export_report"] = got.append
        env["conferma_letture"] = True
        blocked = AssertionError("Readiness phases must not gain network or secrets")
        with patch("builtins.print"), patch.dict("sys.modules", {"google.colab": None}):
            env["transport"] = lambda: (_ for _ in ()).throw(blocked)
            for phase in env["READINESS_PHASES"]:
                env["fase"] = phase
                env["colab_rest"]()
        self.assertEqual(len(got), 5)
        for report in got:
            self.assertEqual(report["status_counts"], {"PASS": 5, "FAIL": 1, "BLOCKED": 81, "NOT_RUN": 1})
            self.assertEqual(report["distinct_operations_attempted_cumulative"], 16)
            self.assertEqual(report["readiness"]["network_attempts"], 0)
            self.assertFalse(report["live_enabled"] or report["sim_mutations_enabled"])
        self.assertEqual(len(got[0]["readiness"]["operations"]), 31)
        self.assertEqual(sum(r["design_status"] == "AGENT_BOUND_CANDIDATE_NOT_AUTHORIZED"
                             for r in got[0]["readiness"]["operations"]), 4)
        self.assertEqual(got[3]["readiness"]["top_level_function_count"], 88)
        self.assertTrue(all(x["authentic_status"] == "NOT_RUN"
                            for x in got[3]["readiness"]["top_level_functions"]))
        self.assertEqual(got[4]["readiness"]["canonical_contract_count"], 137)
        self.assertTrue(all(x["hrm"] == "NOT_PROMOTED"
                            for x in got[4]["readiness"]["canonical_contracts"]))

    def test_round_three_fetch_prioritises_small_catalogue_without_replaying_passes(self):
        self.config = fixture_config()
        market = "53d3eb99-b223-400f-a2ec-b4fa2630b552"

        class R(MockHTTP):
            def open(self, request, timeout):
                path = urlsplit(request.full_url).path
                if path == u.SKILL_LEADERBOARD_PATH:
                    self.calls.append(request)
                    raise TimeoutError()
                if path == u.CATALOG or path.startswith(u.CATALOG + "/" + market):
                    self.calls.append(request)
                    if path == u.CATALOG:
                        body = {"markets": [{"id": market}]}
                    elif path.endswith("/history"):
                        body = {"market_id": market, "interval_minutes": 15, "points": []}
                    else:
                        body = {"agent_id": PIN, "market": {"id": market}}
                    response = io.BytesIO(json.dumps(body).encode())
                    response.status = 200
                    return response
                return super().open(request, timeout)

        mock = R()
        result = self.run_lab(mock, sleep=lambda _: None)
        self.assertEqual([urlsplit(r.full_url).path for r in mock.calls],
                         [u.IDENTITY, u.CATALOG, u.CATALOG + "/" + market,
                          u.CATALOG + "/" + market + "/history", u.SKILL_LEADERBOARD_PATH])
        self.assertIn("limit=1", mock.calls[1].full_url)
        self.assertTrue(all(x.get_method() == "GET" and x.data is None for x in mock.calls))
        self.assertIsNone(mock.calls[-1].get_header("Authorization"))
        rows = {r["path_template"]:r for r in result["operations"] if r["method"] == "GET"}
        self.assertEqual(rows["/api/leaderboard/all"]["status"], "PASS")
        self.assertEqual(rows[u.CATALOG+"/{market_id}/history"]["status"], "PASS")
        self.assertEqual(rows[u.SKILL_LEADERBOARD_PATH]["samples"][0]["attempts"], 1)
        self.assertNotIn(market, json.dumps(result))
        second = R()
        self.assertEqual(self.run_lab(second)["attempts_this_run_including_gate"], 0)

    def test_scope_identity_schema_mismatch_stops_before_scoped_samples(self):
        class R(MockHTTP):
            def open(self, request, timeout):
                self.calls.append(request)
                response = io.BytesIO(json.dumps({"agent_id": PIN}).encode())
                response.status = 200
                return response
        mock = R()
        result = self.run_lab(mock)
        self.assertEqual(result["identity_gate"], "MATCHED_IDENTITY_SCHEMA_MISMATCH")
        self.assertEqual(len(mock.calls), 1)
