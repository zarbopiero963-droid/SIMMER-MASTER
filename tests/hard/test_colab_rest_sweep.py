"""Tests for a Colab REST sweep; no provider credentials or real requests."""
import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "labs" / "colab" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


s = load("sweep_rest")
generator = load("build_rest_sweep_notebook")
KEY = "fixture-secret"
PIN = "fixture-agent"
MID = "832ddd8a-6fd5-49ce-aec9-02955c8a9b91"
INVENTORY = [(x["method"], x["path"])
             for x in json.loads((ROOT / "API_INVENTORY.json").read_bytes())["operations"]]


class MockRequests:
    def __init__(self, *, override=None):
        self.calls = []
        self.override = override or {}

    def open(self, request, timeout):
        path = urlsplit(request.full_url).path
        self.calls.append((request, timeout))
        payload = {
            s.IDENTITY: {"agent_id": PIN, "real_trading_enabled": True, "secret": KEY},
            s.VERSION: {"status": "ok"}, s.CATALOG: {"markets": [{"id": MID}]},
            s.CATALOG + "/" + MID: {"market": {"id": MID}, "agent_id": PIN},
            s.CATALOG + "/" + MID + "/history": {"market_id": MID, "points": [], "interval_minutes": 15},
            s.FAST: {"markets": []}, s.OPPORTUNITIES: {"opportunities": []},
            s.SKILLS: {"skills": []},
        }
        got = self.override.get(path, payload.get(path, {}))
        if type(got) is int:
            raise HTTPError(request.full_url, got, KEY, {"Location": "https://not-simmer.invalid"}, None)
        response = io.BytesIO(got if type(got) is bytes else json.dumps(got).encode())
        response.status = 200
        return response


class SweepTests(unittest.TestCase):
    def test_exact_budget_fixed_host_methods_auth_and_redaction(self):
        mocked = MockRequests()
        report = s.sweep(INVENTORY, KEY, PIN, opener=mocked)
        self.assertEqual(report["inventory_operations"], 88)
        self.assertEqual(len(mocked.calls), 11)
        self.assertEqual(sum(report["status_counts"].values()), 88)
        public = set(s.PUBLIC)
        for request, timeout in mocked.calls:
            parsed = urlsplit(request.full_url)
            self.assertEqual((parsed.scheme, parsed.netloc), ("https", "api.simmer.markets"))
            self.assertEqual(request.method, "GET")
            self.assertIsNone(request.data)
            self.assertEqual(timeout, 8)
            self.assertEqual(request.get_header("Authorization"),
                             None if parsed.path in public else "Bearer " + KEY)
            if parsed.path == s.CATALOG:
                self.assertEqual(parse_qs(parsed.query)["venue"], ["sim"])
        self.assertEqual({row["path_template"] for row in report["operations"] if row["attempted"]},
                         set(s.RUN_ORDER))
        scoped = next(x for x in report["operations"] if x["path_template"] == s.IDENTITY)
        self.assertEqual(scoped["status"], "READ_OBSERVED_CHECKED_PROJECTION")
        self.assertNotIn(KEY, json.dumps(report))
        self.assertNotIn(PIN, json.dumps(report))
        self.assertNotIn(MID, json.dumps(report))
        self.assertFalse(report["live_enabled"] or report["sim_mutations_enabled"])

    def test_stops_on_bad_identity_and_auth_payment_or_rate_limit(self):
        for v in ({"agent_id": "wrong"}, 401, 403, 429, 302,
                  b'{"agent_id":"fixture-agent","agent_id":"other"}'):
            with self.subTest(v=v):
                mock = MockRequests(override={s.IDENTITY: v})
                self.assertEqual(s.sweep(INVENTORY, KEY, PIN, opener=mock)["attempted"], 1)
        for v in (401, 402, 429):
            mock = MockRequests(override={s.HEALTH: v})
            self.assertEqual(s.sweep(INVENTORY, KEY, PIN, opener=mock)["attempted"], 2)

    def test_unsafe_market_id_is_never_sent_and_inventory_never_grants_new_routes(self):
        mock = MockRequests(override={s.CATALOG: {"markets": [{"id": "../trade"}, {"id": "import"}]}})
        report = s.sweep(INVENTORY + [("GET", "/api/sdk/new-route")], KEY, PIN, opener=mock)
        self.assertEqual(report["attempted"], 9)
        self.assertEqual(report["status_counts"]["BLOCKED_NO_SAFE_MARKET_ID"], 2)
        self.assertFalse(any("trade" in req.full_url or "new-route" in req.full_url
                             for req, _ in mock.calls))

    def test_response_caps_and_shape_checks(self):
        for response, code in ((b"x" * (s.MAX_BODY + 1), "RESPONSE_TOO_LARGE"),
                               (b'{"markets":NaN}', "INVALID_JSON"),
                               (b'{"markets": {}}', "RESPONSE_CONTRACT_MISMATCH"),
                               (b'{"markets": []}', "READ_OBSERVED_EMPTY_SAMPLE")):
            mock = MockRequests(override={s.CATALOG: response})
            report = s.sweep(INVENTORY, KEY, PIN, opener=mock)
            self.assertEqual(next(x for x in report["operations"] if x["path_template"] == s.CATALOG)["status"], code)
            self.assertEqual(report["status_counts"]["BLOCKED_NO_SAFE_MARKET_ID"], 2)

    def test_notebook_is_reproducible_inert_and_does_not_follow_redirect(self):
        actual = generator.TARGET.read_text(encoding="utf-8")
        self.assertEqual(actual, generator.build())
        self.assertIsNone(s.NoRedirect().redirect_request(None, None, 302, None, {}, "https://other.invalid"))
        cell = json.loads(actual)["cells"][1]
        with patch("builtins.print") as log, patch("urllib.request.build_opener",
                                                   side_effect=AssertionError("network not authorized")):
            exec(compile("".join(cell["source"]), "notebook", "exec"), {})
        self.assertIn("Nessuna chiamata", log.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
