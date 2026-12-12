"""Offline R01 checks. A mocked transport is never provider evidence."""
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from simmer_master.policy import PROVIDER_ORIGIN, PolicyViolation
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads, _provider_https

PIN = "synthetic-agent"
KEY = "test-value"


class ProviderEffectBoundary(unittest.TestCase):
    def assert_code(self, code, call):
        with self.assertRaises(ProviderError) as error:
            call()
        self.assertEqual(error.exception.code, code)
        return error.exception

    def test_scoped_config_cannot_waive_briefing_effect_fence(self):
        for enabled in (False, True):
            with self.subTest(provider_flag=enabled), patch(
                "simmer_master.rest_reads._provider_https",
                return_value=HttpResponse(200, {"Content-Type": "application/json"},
                                          json.dumps({"agent_id": PIN, "real_trading_enabled": enabled}).encode()),
            ) as outbound:
                reader = SimmerRestReads(KEY, authorised_sim_agent_id=PIN, catalog_enabled=True)
                self.assertFalse(reader.fixture_mode)
                self.assertEqual(reader.agent_identity()["tier"], "unknown")
                self.assertEqual(urlsplit(outbound.call_args.args[1]).path, "/api/sdk/agents/me")
                outbound.reset_mock()
                with patch.object(reader, "_budget") as budget:
                    self.assert_code("BLOCKED_PROVIDER_CONTRACT", reader.briefing)
                    self.assert_code("BLOCKED_PROVIDER_CONTRACT",
                                     lambda: reader._get("/api/sdk/briefing"))
                    self.assert_code("POLICY_DENIED", lambda: reader._get("/api/sdk/context"))
                    budget.assert_not_called()
                outbound.assert_not_called()

    def test_raw_tls_boundary_refuses_effectful_reads(self):
        with patch("simmer_master.rest_reads.anyio.run") as socket:
            for path in ("/api/sdk/briefing", "/api/sdk/context"):
                with self.subTest(path=path), self.assertRaisesRegex(PolicyViolation, "effects"):
                    _provider_https("GET", PROVIDER_ORIGIN + path, {}, 3)
            socket.assert_not_called()

    def test_missing_auth_and_bad_timestamp_remain_distinct(self):
        with patch("simmer_master.rest_reads._provider_https") as outbound:
            reader = SimmerRestReads()
            self.assert_code("BLOCKED_AUTHORIZATION", reader.briefing)
            self.assert_code("VALIDATION_ERROR", lambda: reader.briefing(since="invalid"))
            outbound.assert_not_called()

    def test_payment_required_does_not_retry_or_trust_payment_headers(self):
        with patch("simmer_master.rest_reads._provider_https", return_value=HttpResponse(
            402, {"Payment-Required": "untrusted-header-value"}, b"untrusted-body-value",
        )) as outbound:
            error = self.assert_code("BLOCKED_PROVIDER_CONTRACT", SimmerRestReads().health)
            self.assertEqual(error.status, 402)
            self.assertNotIn("untrusted", str(error))
            self.assertEqual(outbound.call_count, 1)

    def test_public_transport_rejects_credentials_case_insensitively(self):
        with patch("simmer_master.rest_reads.anyio.run") as socket:
            for name in ("AuThOrIzAtIoN", "COOKIE"):
                with self.subTest(name=name), self.assertRaises(PolicyViolation):
                    _provider_https("GET", PROVIDER_ORIGIN + "/api/sdk/health", {name: KEY}, 3)
            socket.assert_not_called()
