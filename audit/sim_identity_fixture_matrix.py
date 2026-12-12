"""Reconcile local error codes without a provider connection or secret."""
import json
from urllib.parse import urlsplit
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads

PIN = "configured-test-id"
KEY = "synthetic-no-provider"
JO = {"Content-Type": "application/json"}

cases = [
    ("missing_key", None, PIN, {"agent_id": PIN, "real_trading_enabled": False}, "BLOCKED_AUTHORIZATION", 0),
    ("missing_pin", KEY, None, {"agent_id": PIN, "real_trading_enabled": False}, "BLOCKED_AUTHORIZATION", 0),
    ("missing_id", KEY, PIN, {"real_trading_enabled": False}, "SCOPE_DENIED", 1),
    ("invalid_id", KEY, PIN, {"agent_id": 41, "real_trading_enabled": False}, "SCOPE_DENIED", 1),
    ("mismatch", KEY, PIN, {"agent_id": "different-test-id", "real_trading_enabled": False}, "SCOPE_DENIED", 1),
    ("true_flag", KEY, PIN, {"agent_id": PIN, "real_trading_enabled": True}, "SCOPE_DENIED", 1),
    ("missing_flag", KEY, PIN, {"agent_id": PIN}, "SCOPE_DENIED", 1),
    ("integer_flag", KEY, PIN, {"agent_id": PIN, "real_trading_enabled": 0}, "SCOPE_DENIED", 1),
    ("null_flag", KEY, PIN, {"agent_id": PIN, "real_trading_enabled": None}, "SCOPE_DENIED", 1),
    ("string_flag", KEY, PIN, {"agent_id": PIN, "real_trading_enabled": "false"}, "SCOPE_DENIED", 1),
    ("not_object", KEY, PIN, [], "SCHEMA_MISMATCH", 1),
    ("not_json", KEY, PIN, b"{", "SCHEMA_MISMATCH", 1),
    ("strict_false", KEY, PIN, {"agent_id": PIN, "real_trading_enabled": False}, "OK", 2),
]
for label, key, pin, payload, expected, requests in cases:
    seen = []
    def fixture(method, url, headers, timeout):
        path = urlsplit(url).path
        seen.append((method, path))
        assert method == "GET"
        if path == "/api/sdk/agents/me":
            return HttpResponse(200,JO,payload if type(payload) is bytes else json.dumps(payload).encode())
        assert path == "/api/sdk/briefing"
        return HttpResponse(200,JO,b'{"checked_at":"2026-12-03T00:00:00Z","venues":{},"performance":{},"opportunities":{}}')
    try:
        SimmerRestReads(key, authorised_sim_agent_id=pin, transport=fixture).briefing()
        observed = "OK"
    except ProviderError as err:
        observed = err.code
    assert (observed, len(seen)) == (expected, requests), label
    print(label, observed, requests, sep=",")
