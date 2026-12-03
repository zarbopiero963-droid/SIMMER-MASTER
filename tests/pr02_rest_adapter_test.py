"""PR02 FAST and HARD fault injection; zero provider or account calls."""
import json
import os
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from simmer_master.policy import PolicyViolation, provider_url, require_read
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads

_PIN = "fixture-agent"
_KEY = "local-fixture-credential"

def response(body=None, status=200, **headers):
    return HttpResponse(
        status, {"Content-Type": "application/json", **headers},
        json.dumps(body).encode() if not isinstance(body, bytes) else body,
    )


class OfflineTransport:
    def __init__(self, *responses):
        self.queue = list(responses)
        self.calls = []

    def __call__(self, method, url, headers, timeout):
        self.calls.append((method, url, headers, timeout))
        result = self.queue.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class Reads(unittest.TestCase):
    def assert_code(self, code, function):
        with self.assertRaises(ProviderError) as err:
            function()
        self.assertEqual(err.exception.code, code)
        self.assertNotIn(_KEY, str(err.exception))
        return err.exception

    def test_exact_origin_and_path_public_without_token(self):
        transport = OfflineTransport(response(b"not json"))
        api = SimmerRestReads(_KEY, authorised_sim_agent_id=_PIN, transport=transport)
        self.assertTrue(api.fixture_mode)
        self.assertEqual(api.health(), {"up": True, "http_status": 200})
        method, url, headers, deadline = transport.calls[0]
        self.assertEqual(method, "GET")
        self.assertEqual(url, "https://api.simmer.markets/api/sdk/health")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(deadline, 10.0)

    def test_method_route_query_and_provider_escapes(self):
        for method, path, query in [
            ("POST", "/api/sdk/health", {}),
            ("DELETE", "/api/sdk/health", {}),
            ("GET", "https://other.invalid/api/sdk/health", {}),
            ("GET", "//api.simmer.markets/api/sdk/health", {}),
            ("GET", "/api/sdk/health/../trade", {}),
            ("GET", "/api/sdk/health", {"url":"x"}),
            ("GET", "/api/sdk/markets", {}),
            ("GET", "/api/sdk/trade", {}),
            ("GET", "/api/sdk/troubleshoot", {}),
            ("GET", "/api/sdk/agents/me", {"include": "pnl"}),
            ("GET", "/api/sdk/briefing", {"venue":"sim"}),
        ]:
            with self.subTest(method=method, path=path, query=query):
                with self.assertRaises(PolicyViolation):
                    require_read(method, path, query)
        self.assertEqual(urlsplit(provider_url("/api/sdk/briefing", {
            "since":"a&venue=oops",
        })).query, "since=a%26venue%3Doops")

    def test_no_ambient_key_or_host_overrides(self):
        transport = OfflineTransport()
        with patch.dict(os.environ, {"SIMMER_API_KEY": _KEY, "SIMMER_API_URL": "https://wrong.invalid"}):
            self.assert_code("BLOCKED_AUTHORIZATION", SimmerRestReads(
                authorised_sim_agent_id=_PIN, transport=transport,
            ).agent_identity)
            self.assert_code("BLOCKED_AUTHORIZATION", SimmerRestReads(
                _KEY, transport=transport,
            ).agent_identity)
        self.assertEqual(transport.calls, [])

    def test_identity_verifies_same_scope_and_redacts(self):
        transport = OfflineTransport(response({
            "agent_id": _PIN, "real_trading_enabled":False, "balance_usdc": 10,
            "wallet_address":"opaque-private-fixture", "plan":"elite", "rate_limits":{"unknown":999},
        }))
        api = SimmerRestReads(_KEY, authorised_sim_agent_id=_PIN, transport=transport)
        data = api.agent_identity()
        self.assertEqual(set(data), {"account_ref", "tier", "quota_evidence_ref"})
        self.assertNotIn(_PIN, data["account_ref"])
        self.assertTrue(data["account_ref"].startswith("agent-sha256:"))
        self.assertEqual(data["tier"], "unknown")
        self.assertIsNone(data["quota_evidence_ref"])
        self.assertEqual(transport.calls[0][2]["Authorization"], "Bearer " + _KEY)
        self.assert_code("POLICY_DENIED", lambda: api.agent_identity(include="pnl"))
        self.assertEqual(len(transport.calls), 1)

    def test_briefing_never_reached_for_wrong_or_unknown_scope(self):
        for identity in [
            {"agent_id":"different-fixture", "real_trading_enabled":False},
            {"agent_id":_PIN, "real_trading_enabled":True},
            {"agent_id":_PIN},
            {"agent_id":_PIN, "real_trading_enabled":0},
        ]:
            with self.subTest(identity=identity):
                transport = OfflineTransport(response(identity))
                api = SimmerRestReads(_KEY, authorised_sim_agent_id=_PIN, transport=transport)
                self.assert_code("SCOPE_DENIED", api.briefing)
                self.assertEqual(len(transport.calls), 1)

    def test_briefing_keeps_only_scoped_data_and_exact_decimal(self):
        transport = OfflineTransport(
            response({"agent_id":_PIN, "real_trading_enabled":False}),
            response(b'{"venues":{"sim":{"currency":"SIM","balance":1.1234567890123456789,'
                     b'"pnl":null,"positions_count":1,"total_exposure":12},'
                     b'"polymarket":{"currency":"USDC","balance":999}},'
                     b'"opportunities":{"private":"unmodelled"},"risk_alerts":[{"private":"unmodelled"}],'
                     b'"performance":{"total_pnl":99},"checked_at":"2026-12-03T00:00:00Z"}'),
        )
        api = SimmerRestReads(_KEY, authorised_sim_agent_id=_PIN, transport=transport)
        self.assert_code("VALIDATION_ERROR", lambda: api.briefing(since="2026-99-03"))
        self.assertEqual(transport.calls, [])
        data = api.briefing(since="2026-12-03T00:00:00+00:00")
        self.assertEqual(data["sim"], {
            "balance":"1.1234567890123456789", "pnl": None,
            "positions_count":1, "total_exposure":None,
        })
        self.assertEqual(data["opportunities"]["status"], "unverified")
        self.assertEqual(data["risk"]["records"], [])
        self.assertNotIn("polymarket", repr(data))
        self.assertNotIn("unmodelled", repr(data))
        self.assertIn("%2B00%3A00", transport.calls[-1][1])
        self.assertTrue(transport.calls[-1][1].startswith("https://api.simmer.markets/api/sdk/briefing?"))

    def test_version_filters_and_projection(self):
        transport = OfflineTransport(response({
            "status":"deprecated", "message":"arbitrary provider text never copied",
        }), response({"status":"unsupported-by-contract"}))
        api = SimmerRestReads(_KEY, transport=transport)
        self.assert_code("VALIDATION_ERROR", lambda: api.version_check(sdk_version="1.0&next=other"))
        result = api.version_check(sdk_version="0.27.3")
        self.assertEqual(result["records"][0]["fields"][0]["value"], "deprecated")
        self.assertNotIn("arbitrary", repr(result))
        self.assertNotIn("Authorization", transport.calls[0][2])
        self.assert_code("SCHEMA_MISMATCH", api.version_check)

    def test_faults_no_redirect_retries_or_unsubstantiated_plan_claim(self):
        for fault, code in [
            (response(b"token", status=302, Location="https://other.invalid/"), "POLICY_DENIED"),
            (response(b"token", status=307, Location="https://other.invalid/"), "POLICY_DENIED"),
            (response(b"token", status=401), "BLOCKED_AUTHORIZATION"),
            (response(b"token", status=403), "BLOCKED_AUTHORIZATION"),
            (response(b"token", status=429, **{"Retry-After":"7"}), "RATE_LIMITED"),
            (response(b"token", status=503), "UPSTREAM_UNAVAILABLE"),
            (TimeoutError(_KEY), "TIMEOUT"),
            (OSError(_KEY), "UPSTREAM_UNAVAILABLE"),
        ]:
            with self.subTest(code=code):
                transport = OfflineTransport(fault)
                api = SimmerRestReads(_KEY, authorised_sim_agent_id=_PIN, transport=transport)
                error = self.assert_code(code, api.agent_identity)
                if code == "RATE_LIMITED":
                    self.assertEqual(error.retry_after_ms, 7000)
                self.assertEqual(len(transport.calls), 1)

    def test_json_type_duplicate_size_nonfinite_and_nonjson(self):
        for data in [
            response(b'{"status":"ok","status":"blocked"}'), response(b'{"status":NaN}'),
            response(b"x" * (1024*1024+1)), response(b"[]"), response(b"\xff"),
            response(b'{"status":"ok"}', **{"Content-Type":"text/plain"}),
        ]:
            transport = OfflineTransport(data)
            self.assert_code("SCHEMA_MISMATCH", SimmerRestReads(transport=transport).version_check)

    def test_per_route_local_budget_and_resume(self):
        transport = OfflineTransport(*([response({"status":"ok"})] * 31))
        api = SimmerRestReads(transport=transport)
        with patch("simmer_master.rest_reads.time.monotonic", return_value=100):
            for _ in range(30):
                api.version_check()
            error = self.assert_code("RATE_LIMITED", api.version_check)
            self.assertEqual(error.retry_after_ms, 60000)
        self.assertEqual(len(transport.calls), 30)
        with patch("simmer_master.rest_reads.time.monotonic", return_value=161):
            api.version_check()
        self.assertEqual(len(transport.calls), 31)

if __name__ == "__main__":
    unittest.main()

class ExplicitPublicProxy(unittest.TestCase):
    def test_proxy_hook_is_public_and_keyless_even_with_scoped_configured(self):
        from unittest.mock import patch
        from simmer_master.rest_reads import HttpResponse, SimmerRestReads
        with patch("simmer_master.rest_reads._provider_https") as https:
            https.return_value = HttpResponse(200, {"content-type": "application/json"},
                b'{"agent_id":"qa","real_trading_enabled":false}')
            client = SimmerRestReads("never-forward-to-public", authorised_sim_agent_id="qa",
                                     public_health_proxy="http://127.0.0.1:8080")
            self.assertEqual(client.health()["http_status"], 200)
            args, kw = https.call_args
            self.assertNotIn("Authorization", args[2])
            self.assertEqual(kw["public_health_proxy"], "http://127.0.0.1:8080")
            client.agent_identity()
            args, kw = https.call_args
            self.assertIn("Authorization", args[2])
            self.assertEqual(kw, {})
        with self.assertRaises(ValueError):
            SimmerRestReads(public_health_proxy="http://user:pass@127.0.0.1:8080")
