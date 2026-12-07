import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "labs" / "colab" / "check_public_http.py"
NOTEBOOK = ROOT / "labs" / "colab" / "SIMMER_LAB_UNICO.ipynb"


class PublicProbeTests(unittest.TestCase):
    def test_notebook_defaults_to_no_new_read(self):
        cell = "".join(json.loads(NOTEBOOK.read_bytes())["cells"][-1]["source"])
        env = {}
        with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
            exec(compile(cell, "colab-public", "exec"), env)
        self.assertIs(env["conferma_mcp_pubblico"], False)
        self.assertEqual(env["PUBLIC_RUNNER"], RUNNER.read_text(encoding="utf-8"))

    def test_actual_loopback_client_and_gateway_redact_results(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        groups = ("sdk_agents", "native_agents", "polymarket", "kalshi")
        rows = {group:[{"rank":1, "total_trades":17, "agent_name":"not-retained"}]
                for group in groups}
        seen = []

        def upstream(method, url, headers, timeout, **_):
            seen.append((method,url,set(k.lower() for k in headers)))
            return HttpResponse(200, {"content-type": "application/json"}, json.dumps(rows).encode())

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, verify)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][:2],("GET","https://api.simmer.markets/api/leaderboard/all?limit=1"))
        self.assertNotIn("authorization", seen[0][2])
        self.assertEqual(result["status"],"PROVIDER_READ_OBSERVED")
        self.assertRegex(result["projection_sha256"],"^[a-f0-9]{64}$")
        self.assertNotIn("not-retained", json.dumps(result))
        self.assertEqual(result["hard_real_mcp_promoted"],0)

    def test_transport_failure_report_contains_only_fixed_error(self):
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        with patch("simmer_master.rest_reads._provider_https", side_effect=OSError("sensitive diagnostic")):
            result = helper["run_public_http"]("b"*40, verify)
        self.assertEqual(result["status"],"PROVIDER_OBSERVATION_FAILED")
        self.assertEqual(result["code"],"UPSTREAM_UNAVAILABLE")
        self.assertNotIn("sensitive diagnostic", json.dumps(result))
