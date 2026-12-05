"""Contract and boundary checks; no provider credentials or real requests."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from simmer_master.rest_reads import HttpResponse, SimmerRestReads

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("colab_lab", ROOT / "labs/colab/check_lab.py")
lab = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lab)


class ColabLab(unittest.TestCase):
    def test_denominators_and_unpromoted_gate_set(self):
        self.assertEqual(len(lab.frozen_schemas()), 137)
        self.assertEqual([x["status"] for x in lab.plans()], ["NOT_RUN"] * 24)
        self.assertIn("HRM-05", {x["case_id"] for x in lab.plans()})

    def test_missing_secret_does_not_run(self):
        with self.assertRaises(lab.LabError):
            lab.run_lab("a" * 40, key="read-key", pin=None)

    def test_wrong_identity_or_live_flag_blocks_before_mcp(self):
        for identity in ({"agent_id": "other", "real_trading_enabled": False},
                         {"agent_id": "synthetic-pin", "real_trading_enabled": True},
                         {"agent_id": "synthetic-pin"},
                         {"agent_id": "synthetic-pin", "real_trading_enabled": "false"}):
            with self.subTest(identity=identity):
                calls = []
                def send(method, url, headers, timeout):
                    calls.append((method, url))
                    return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(identity).encode())
                reads = SimmerRestReads(api_key="read-key", authorised_sim_agent_id="synthetic-pin",
                                         transport=send)
                with patch.object(lab, "SimmerRestReads", return_value=reads), patch.object(lab.anyio, "run") as client:
                    result = lab.run_lab("b"*40, key="read-key", pin="synthetic-pin")
                client.assert_not_called()
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0], "GET")
                self.assertTrue(calls[0][1].endswith("/api/sdk/agents/me"))
                self.assertEqual(result["checks"], [
                    {"check": "READ_EXECUTION", "status": "BLOCKED_OR_FAILED", "code": "SCOPE_DENIED"}])
                self.assertNotIn("synthetic-pin", json.dumps(result))
                self.assertNotIn("read-key", json.dumps(result))
                self.assertFalse(result["sim_mutations_enabled"])

    def test_real_client_and_real_stdio_server_offline(self):
        result = lab.run_lab("c"*40)
        self.assertEqual([c["status"] for c in result["checks"]],
                         ["PASS_LOCAL", "PASS_LOCAL_NEGATIVE", "PASS_LOCAL_NEGATIVE"])
        self.assertEqual(result["checks"][0]["discovered"], 4)
        self.assertEqual(result["canonical_schemas_checked"], 137)
        self.assertEqual(result["websocket"], "BLOCKED_PROVIDER_CONTRACT")
        self.assertFalse(result["live_enabled"])
        self.assertTrue(all(c["status"] == "NOT_RUN" for c in result["cases"]))

    def test_notebook_defaults_are_inert(self):
        notebook = json.loads((ROOT / "labs/colab/SIMMER_MASTER_MCP_TEST_CENTER.ipynb").read_bytes())
        cell = notebook["cells"][1]
        self.assertEqual(cell["outputs"], [])
        with patch("builtins.print") as log:
            exec(compile("".join(cell["source"]), "notebook", "exec"), {})
        self.assertTrue(log.call_args.args[0].startswith("Nessuna esecuzione"))
