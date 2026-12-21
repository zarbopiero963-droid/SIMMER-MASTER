import csv
import json
from dataclasses import replace
from pathlib import Path
import unittest

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_safe import SXSafeRead, TORONTO_CHAIN_ID, WALLET_READ, WalletReadBinding
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO, ReadError

PROXY = "0x" + "ab" * 20
SAFE = "0x" + "ac" * 20
SIGNER = "0x" + "ad" * 20
RECIPIENT = "0x" + "ae" * 20
SESSION = "owner-history-session"
ACCOUNT = Account(TORONTO, "account-A", "portfolio-A", "USDC")


class WalletFixtures(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.binding = WalletReadBinding(
            TORONTO, ACCOUNT, TORONTO_CHAIN_ID, frozenset({WALLET_READ}),
            PROXY, SAFE, frozenset({SESSION}),
        )
        self.context = dict(profile=TORONTO, account=ACCOUNT, chain_id=TORONTO_CHAIN_ID)
        self.client = SXSafeRead(self.binding, self.fixture)

    def fixture(self, *args):
        self.calls.append(args)
        return self.reply

    def payload(self, data):
        self.reply = (200, json.dumps({"status": "success", "data": data}).encode())

    def read(self, operation, **params):
        return self.client.read(operation, **self.context, **params)["data"]

    def denied(self, code, operation, **params):
        before = len(self.calls)
        with self.assertRaises(ReadError) as e:
            self.read(operation, **params)
        self.assertEqual(e.exception.code, code)
        self.assertEqual(len(self.calls), before)

    def invalid(self, code, operation, **params):
        with self.assertRaises(ReadError) as e:
            self.read(operation, **params)
        self.assertEqual(e.exception.code, code)

    def test_six_pinned_wallet_routes_wire_contract(self):
        fixtures = (
            ("getUserProxy", "/user/proxy", {}, (),
             {"obv3ProxyWalletAddress": PROXY, "deployed": False, "multisigSafeAddress": SAFE}),
            ("getPendingDeployProxy", "/user/pending-deploy-proxy", {}, (),
             {"pending": False, "sessionId": None}),
            ("getPendingTransferToProxy", "/user/transfer-to-proxy/pending", {}, (),
             {"sessionIds": []}),
            ("getTransferToProxyStatus", "/user/transfer-to-proxy/status", {"sessionId": SESSION},
             (("sessionId", SESSION),), {"sessionId": SESSION, "status": "SUCCESS"}),
            ("getUserMultisigProxy", "/user/multisig/proxy/" + RECIPIENT,
             {"proxyAddress": RECIPIENT}, (), {"address": RECIPIENT, "exists": True, "deployed": False}),
            ("getUserMultisigInfo", "/user/multisig/" + SAFE + "/info", {"safeAddress": SAFE},
             (), {"safeAddress": SAFE, "owners": [SIGNER], "threshold": 1, "nonce": 0,
                  "pendingTransaction": None}),
        )
        index = (Path(__file__).parents[1] / "evidence/total-reconciliation-20261218/"
                 "SX_BET_OPENAPI_OPERATION_INDEX.csv").read_text()
        pinned = {row["operation_id"]: row for row in csv.DictReader(index.splitlines())}
        placeholders = {"getUserMultisigInfo": (SAFE, "{safeAddress}"),
                        "getUserMultisigProxy": (RECIPIENT, "{proxyAddress}")}
        for op, path, params, query, data in fixtures:
            with self.subTest(op):
                expected_path = path.replace(*placeholders[op]) if op in placeholders else path
                self.assertEqual(pinned[op]["method"], "GET")
                self.assertEqual(pinned[op]["path"], expected_path)
                self.assertEqual(json.loads(pinned[op]["security_declared"]), [{"SxApiKey": []}])
                self.payload(data)
                result = self.read(op, **params)
                self.assertEqual(self.calls[-1], ("GET", ORIGIN + path, query))
                self.assertEqual({k: result[k] for k in data}, data)
        self.assertEqual(len(self.calls), 6)

    def test_no_scope_inheritance_or_expansion_of_grant(self):
        for scopes in ((), ("ACCOUNT_READ",), ("MARKET_DATA_READ",), ("WALLET_ADMIN",), ("WALLET_DEPOSIT",)):
            with self.subTest(scopes):
                self.client = SXSafeRead(replace(self.binding, scopes=frozenset(scopes)), self.fixture)
                self.denied("WALLET_SCOPE_DENIED", "getUserProxy")
        with self.assertRaisesRegex(ReadError, "INVALID_WALLET_SCOPE"):
            replace(self.binding, scopes=frozenset({WALLET_READ, "WALLET_*"}))
        self.client = SXSafeRead(replace(self.binding, scopes=frozenset({WALLET_READ, "WALLET_ADMIN"})), self.fixture)
        self.payload({"deployed": False})
        self.assertIs(self.read("getUserProxy")["deployed"], False)
        self.denied("OPERATION_NOT_AVAILABLE", "deployUserProxy")

    def test_toronto_chain_account_profile_namespace_before_transport(self):
        live = Profile("sx_bet", Environment.LIVE)
        wrong_provider = Profile("other", Environment.TORONTO)
        for changes in ({"profile": live}, {"profile": wrong_provider}, {"chain_id": 4162},
                        {"chain_id": str(TORONTO_CHAIN_ID)}, {"account": replace(ACCOUNT, profile=live)},
                        {"account": replace(ACCOUNT, account="account-B")},
                        {"account": replace(ACCOUNT, portfolio="portfolio-B")},
                        {"account": replace(ACCOUNT, currency="USD")}, {"account": ACCOUNT.account}):
            with self.subTest(changes):
                context = self.context | changes
                with self.assertRaisesRegex(ReadError, "WALLET_CONTEXT_DENIED"):
                    self.client.read("getUserProxy", **context)
                self.assertEqual(self.calls, [])
        for changes in ({"profile": live}, {"chain_id": 4162}, {"account": replace(ACCOUNT, profile=live)}):
            with self.assertRaisesRegex(ReadError, "INVALID_WALLET_CONTEXT"):
                replace(self.binding, **changes)

    def test_allowlist_denies_writes_overrides_and_malformed_path(self):
        for op in ("POST", "deployUserProxy", "transferToProxy", "prepareUserMultisigWithdraw",
                   "executeUserMultisigWithdraw", "cancelUserMultisigTransaction", "getUserBalanceV3",
                   "https://api.sx.bet", "/user/multisig/"):
            self.denied("OPERATION_NOT_AVAILABLE", op)
        self.denied("INVALID_QUERY", "getUserProxy", method="POST")
        self.denied("INVALID_QUERY", "getUserProxy", origin="https://api.sx.bet")
        self.denied("INVALID_QUERY", "getUserMultisigInfo")
        self.denied("INVALID_QUERY", "getUserMultisigProxy", safeAddress=SAFE)
        for address in ("../../live", RECIPIENT + "/info", RECIPIENT + "?x=y", "", None):
            self.denied("WALLET_ADDRESS_DENIED", "getUserMultisigProxy", proxyAddress=address)
        self.denied("WALLET_ADDRESS_DENIED", "getUserMultisigInfo", safeAddress=RECIPIENT)

    def test_owned_safe_and_proxy_response_identity(self):
        self.payload({"safeAddress": RECIPIENT})
        self.invalid("WALLET_RESPONSE_IDENTITY_MISMATCH", "getUserMultisigInfo", safeAddress=SAFE)
        self.payload({"address": PROXY, "exists": True, "deployed": True})
        self.invalid("WALLET_RESPONSE_IDENTITY_MISMATCH", "getUserMultisigProxy", proxyAddress=RECIPIENT)
        for data in ({"obv3ProxyWalletAddress": RECIPIENT}, {"multisigSafeAddress": RECIPIENT}):
            self.payload(data)
            self.invalid("WALLET_RESPONSE_IDENTITY_MISMATCH", "getUserProxy")
        self.payload({"safeAddress": "0x" + SAFE[2:].upper(), "nonce": 0})
        self.assertEqual(self.read("getUserMultisigInfo", safeAddress="0x" + SAFE[2:].upper())["nonce"], 0)
        self.assertEqual(self.calls[-1][1], ORIGIN + "/user/multisig/" + SAFE + "/info")

    def test_unbound_observation_does_not_authorize_an_address(self):
        self.client = SXSafeRead(replace(self.binding, safe_address=None), self.fixture)
        self.payload({"obv3ProxyWalletAddress": PROXY, "deployed": True, "multisigSafeAddress": SAFE})
        self.assertEqual(self.read("getUserProxy")["multisigSafeAddress"], SAFE)
        self.denied("WALLET_ADDRESS_DENIED", "getUserMultisigInfo", safeAddress=SAFE)

    def test_historical_session_is_exact_context_not_learned_from_response(self):
        self.payload({"sessionIds": ["different-session"]})
        self.read("getPendingTransferToProxy")
        self.denied("TRANSFER_SESSION_DENIED", "getTransferToProxyStatus", sessionId="different-session")
        self.payload({"sessionIds": []})
        self.assertEqual(self.read("getPendingTransferToProxy")["sessionIds"], [])
        self.payload({"sessionId": SESSION, "status": "FAILED"})
        self.assertEqual(self.read("getTransferToProxyStatus", sessionId=SESSION)["status"], "FAILED")
        self.payload({"sessionId": "different-session", "status": "SUCCESS"})
        self.invalid("WALLET_RESPONSE_IDENTITY_MISMATCH", "getTransferToProxyStatus", sessionId=SESSION)

    def test_distinguishes_false_empty_unknown_and_provider_unavailable(self):
        self.payload({"obv3ProxyWalletAddress": PROXY, "deployed": False, "multisigSafeAddress": None})
        self.assertIs(self.read("getUserProxy")["deployed"], False)
        self.payload({})
        self.assertIsNone(self.read("getUserProxy")["deployed"])
        self.assertIsNone(self.read("getPendingTransferToProxy")["sessionIds"])
        self.payload({"safeAddress": SAFE, "owners": None, "threshold": None, "nonce": None})
        unknown = self.read("getUserMultisigInfo", safeAddress=SAFE)
        self.assertEqual(unknown["pendingState"], "UNKNOWN")
        self.assertIsNone(unknown["nonce"])
        self.payload({"safeAddress": SAFE, "pendingTransaction": None})
        self.assertEqual(self.read("getUserMultisigInfo", safeAddress=SAFE)["pendingState"], "NONE")
        self.reply = (503, b'{"message":"provider-secret"}')
        self.invalid("PROVIDER_UNAVAILABLE", "getUserProxy")

    def test_pending_metadata_no_calldata_typed_data_or_signatures(self):
        self.payload({"safeAddress": SAFE, "owners": [SIGNER], "threshold": 1, "nonce": 2,
                      "signature": "fixture-excluded",
                      "pendingTransaction": {"safeTxHash": "0x" + "ef" * 32, "nonce": 2,
                      "kind": "unknown", "confirmedBy": [], "confirmationsRequired": 1,
                      "isExecutable": False, "typedData": {"opaque": "fixture-excluded"},
                      "operation": 0, "data": "0x00", "to": PROXY, "value": "0"}})
        result = self.read("getUserMultisigInfo", safeAddress=SAFE)
        self.assertEqual(result["pendingState"], "PRESENT")
        self.assertEqual(result["pendingTransaction"]["nonce"], 2)
        self.assertIs(result["pendingTransaction"]["isExecutable"], False)
        self.assertNotIn("fixture-excluded", json.dumps(result))
        self.assertNotIn("data", result["pendingTransaction"])

    def test_schema_errors_fail_closed_and_never_look_like_empty_records(self):
        for data in (
            {}, {"safeAddress": SAFE, "nonce": True}, {"safeAddress": SAFE, "threshold": 0},
            {"safeAddress": SAFE, "nonce": -1}, {"safeAddress": SAFE, "owners": ["not-address"]},
            {"safeAddress": SAFE, "owners": [SIGNER], "threshold": 2},
            {"safeAddress": SAFE, "owners": [SIGNER, "0x" + SIGNER[2:].upper()]},
            {"safeAddress": SAFE, "nonce": 1, "pendingTransaction": {"nonce": 0}},
            {"safeAddress": SAFE, "pendingTransaction": {"typedData": []}},
        ):
            self.payload(data)
            self.invalid("INVALID_RESPONSE", "getUserMultisigInfo", safeAddress=SAFE)
        for data in ({"sessionId": SESSION, "status": "MAYBE"}, {"status": "SUCCESS"}):
            self.payload(data)
            self.invalid("INVALID_RESPONSE", "getTransferToProxyStatus", sessionId=SESSION)
        self.payload({"address": RECIPIENT, "exists": False, "deployed": True})
        self.invalid("INVALID_RESPONSE", "getUserMultisigProxy", proxyAddress=RECIPIENT)
        for body in (b'{"status":"success","status":"success","data":{}}',
                     b'{"status":"success","data":{"nonce":NaN}}', b'[]', b'garbage'):
            self.reply = (200, body)
            self.invalid("INVALID_RESPONSE", "getUserProxy")

    def test_http_errors_retained_single_transport_no_fallback_or_echo(self):
        for status, code in ((400, "PROVIDER_BAD_REQUEST"), (401, "PROVIDER_UNAUTHENTICATED"),
                             (403, "PROVIDER_DENIED"), (409, "PROVIDER_CONFLICT"),
                             (429, "PROVIDER_RATE_LIMIT"), (503, "PROVIDER_UNAVAILABLE"),
                             (302, "PROVIDER_HTTP_ERROR")):
            before = len(self.calls)
            self.reply = (status, b'fixture-sensitive-value')
            with self.assertRaises(ReadError) as e:
                self.read("getUserProxy")
            self.assertEqual(e.exception.http_status, status)
            self.assertEqual(str(e.exception), code)
            self.assertEqual(self.calls[before:], [("GET", ORIGIN + "/user/proxy", ())])
        def disconnected(*args):
            raise TimeoutError("fixture-sensitive-value")
        self.client = SXSafeRead(self.binding, disconnected)
        self.invalid("TRANSPORT_FAILED", "getUserProxy")


if __name__ == "__main__":
    unittest.main()
