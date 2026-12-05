import json
import unittest
from urllib.parse import urlsplit

from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads

PIN = "synthetic-pinned-agent"
PATH = "/api/sdk/agents/me"


class IdentityPolicy(unittest.TestCase):
    def make_reader(self, payload, *, pin=PIN, key="synthetic-key"):
        requests = []
        def transport(method, url, headers, timeout):
            requests.append((method,urlsplit(url).path))
            if requests[-1] != ("GET",PATH):
                self.fail("An identity-only test reached a second route.")
            return HttpResponse(200, {"content-type": "application/json"}, json.dumps(payload).encode())
        return SimmerRestReads(key, authorised_sim_agent_id=pin, transport=transport), requests

    def test_only_identity_projection_for_matching_flag_true(self):
        reader, calls = self.make_reader({"agent_id":PIN,"real_trading_enabled":True,
                                         "wallet_address":"opaque-wallet-fixture","balance_usdc":99,"plan":"elite"})
        self.assertEqual(set(reader.agent_identity()),{"account_ref","tier","quota_evidence_ref"})
        self.assertEqual(reader.agent_identity()["tier"],"unknown")
        self.assertEqual(calls,[("GET",PATH),("GET",PATH)])
        for strict in (reader._verify_sim_identity, reader.briefing):
            with self.assertRaisesRegex(ProviderError,"SIM-only account") as err:
                strict()
            self.assertEqual(err.exception.code,"SCOPE_DENIED")
        self.assertEqual(calls,[("GET",PATH)]*4)

    def test_fixed_redacted_diagnostic_per_identity_failure(self):
        for payload, reason in [
            ({"agent_id":"\ud800","real_trading_enabled":False},"missing or malformed"),
            ({"agent_id":"other","real_trading_enabled":False},"does not match"),
        ]:
            with self.subTest(reason=reason):
                reader,calls=self.make_reader(payload)
                with self.assertRaisesRegex(ProviderError,reason) as err:
                    reader.agent_identity()
                self.assertEqual(err.exception.code,"SCOPE_DENIED")
                self.assertNotIn(PIN,str(err.exception))
                self.assertEqual(calls,[("GET",PATH)])

    def test_flag_is_independent_of_identity_but_required_for_strict_reads(self):
        for payload, reason in [
            ({"agent_id":PIN},"lacks the documented trading flag"),
            ({"agent_id":PIN,"real_trading_enabled":None},"does not match its documented type"),
            ({"agent_id":PIN,"real_trading_enabled":0},"does not match its documented type"),
            ({"agent_id":PIN,"real_trading_enabled":"false"},"does not match its documented type"),
        ]:
            with self.subTest(reason=reason):
                reader,calls=self.make_reader(payload)
                self.assertTrue(reader.agent_identity()["account_ref"].startswith("agent-sha256:"))
                with self.assertRaisesRegex(ProviderError,reason) as err:
                    reader._verify_sim_identity()
                self.assertEqual(err.exception.code,"SCOPE_DENIED")
                self.assertNotIn(PIN,str(err.exception))
                self.assertEqual(calls,[("GET",PATH)]*2)

    def test_configuration_rejected_without_transport(self):
        for opts, reason in [({"pin":None},"identity pin"),({"key":None},"scoped key")]:
            reader,calls=self.make_reader({"agent_id":PIN,"real_trading_enabled":False},**opts)
            with self.assertRaisesRegex(ProviderError,reason) as err:
                reader.agent_identity()
            self.assertEqual(err.exception.code,"BLOCKED_AUTHORIZATION")
            self.assertEqual(calls,[])
