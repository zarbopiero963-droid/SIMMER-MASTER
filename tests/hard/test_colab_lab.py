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

    def test_sdk_portfolio_wrong_identity_or_live_flag_blocks_before_mcp(self):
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
                with (patch.object(lab, "SimmerRestReads", return_value=reads),
                      patch.object(lab, "check_sdk"),
                      patch.object(lab.anyio, "run") as client):
                    result = lab.run_lab("b"*40, key="read-key", pin="synthetic-pin", sdk=Path("fixture"))
                client.assert_not_called()
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0], "GET")
                self.assertTrue(calls[0][1].endswith("/api/sdk/agents/me"))
                self.assertEqual(result["checks"], [
                    {"check": "READ_EXECUTION", "status": "BLOCKED_OR_FAILED", "code": "SCOPE_DENIED"}])
                self.assertNotIn("synthetic-pin", json.dumps(result))
                self.assertNotIn("read-key", json.dumps(result))
                self.assertFalse(result["sim_mutations_enabled"])

    def test_provider_read_preflight_accepts_matching_identity_independent_of_flag(self):
        for identity in ({"agent_id": "synthetic-pin", "real_trading_enabled": True},
                         {"agent_id": "synthetic-pin"},
                         {"agent_id": "other", "real_trading_enabled": True}):
            with self.subTest(identity=identity):
                calls = []
                def send(method, url, headers, timeout):
                    calls.append((method, url))
                    return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(identity).encode())
                reads = SimmerRestReads(api_key="read-key", authorised_sim_agent_id="synthetic-pin",
                                         transport=send)
                with (patch.object(lab, "SimmerRestReads", return_value=reads),
                      patch.object(lab.anyio, "run") as client):
                    result = lab.run_lab("b"*40, key="read-key", pin="synthetic-pin")
                same = identity["agent_id"] == "synthetic-pin"
                self.assertEqual(client.call_count, int(same))
                self.assertEqual(result["checks"][0]["check"],
                                 "READ_IDENTITY_PREFLIGHT" if same else "READ_EXECUTION")
                self.assertEqual(calls, [("GET", "https://api.simmer.markets/api/sdk/agents/me")])
                self.assertFalse(result["live_enabled"])
                self.assertFalse(result["sim_mutations_enabled"])
                self.assertTrue(all(c["status"] == "NOT_RUN" for c in result["cases"]))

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

    def test_notebook_renders_all_cases_and_exports_current_report(self):
        import tempfile
        from types import ModuleType, SimpleNamespace

        notebook = json.loads((ROOT / "labs/colab/SIMMER_MASTER_MCP_TEST_CENTER.ipynb").read_bytes())
        ns = {}
        with patch("builtins.print"):
            exec(compile("".join(notebook["cells"][1]["source"]), "notebook", "exec"), ns)
        result = {
            "sha": "a" * 40, "mode": "offline", "live_enabled": False, "sim_mutations_enabled": False,
            "canonical_schemas_checked": 137, "cases": lab.plans(),
            "checks": [{"check": "MCP_STDIO_DISCOVERY", "status": "PASS_LOCAL", "discovered": 4},
                       {"check": "sm_get_health", "status": "PASS_LOCAL_NEGATIVE", "code": "VALIDATION_ERROR"},
                       {"check": "sm_agent_status", "status": "PASS_LOCAL_NEGATIVE", "code": "BLOCKED_AUTHORIZATION"}],
        }
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            source = folder / "raw.json"
            source.write_text(json.dumps(result), encoding="utf-8")
            with patch("builtins.print") as log:
                target = ns["present_report"](source, folder, 0, "a" * 40, "offline")
                output = "\n".join(" ".join(map(str, c.args)) for c in log.call_args_list)
            self.assertEqual(target.name, "simmer-colab-redacted.json")
            self.assertEqual(target.read_bytes(), source.read_bytes())
            self.assertIn("Esito prove offline: PASS", output)
            self.assertIn("4 strumenti esposti", output)
            self.assertIn("Collaudi autentici: 0/24", output)
            self.assertEqual(sum(f"HRM-{n:02}" in output for n in range(1, 25)), 24)

            google, colab = ModuleType("google"), ModuleType("google.colab")
            google.colab = colab
            seen = []
            colab.files = SimpleNamespace(download=seen.append)
            with patch.dict("sys.modules", {"google": google, "google.colab": colab}):
                ns["_report_ready"] = target
                exec(compile("".join(notebook["cells"][2]["source"]), "download", "exec"), ns)
            self.assertEqual(seen, [str(target)])

            with patch("builtins.print") as log:
                ns["present_report"](source, folder, 1, "a" * 40, "offline")
                self.assertIn(("Esito prove offline:", "FAIL"), [c.args for c in log.call_args_list])
            result["live_enabled"] = True
            source.write_text(json.dumps(result), encoding="utf-8")
            with self.assertRaises(ValueError):
                ns["present_report"](source, folder, 0, "a" * 40, "offline")
            self.assertFalse(json.loads(target.read_bytes())["live_enabled"])

    def test_agent_id_diagnostic_only_allows_a_single_identity_read(self):
        import io
        from types import SimpleNamespace
        from urllib.error import HTTPError

        notebook = json.loads((ROOT / "labs/colab/SIMMER_TROVA_AGENT_ID.ipynb").read_bytes())
        ns = {}
        with patch("builtins.print") as log:
            exec(compile("".join(notebook["cells"][1]["source"]), "notebook", "exec"), ns)
        self.assertIn("Nessuna chiamata", log.call_args.args[0])
        calls = []

        def fixture(raw):
            def send(request, timeout):
                calls.append((request, timeout))
                response = io.BytesIO(raw)
                response.status = 200
                return response
            return SimpleNamespace(open=send)

        lookup = ns["diagnostica_identita_sim"]
        secret = "fixture-only-key"
        run = lambda **data: lookup(secret, opener=fixture(json.dumps(data).encode()))
        report, agent = run(agent_id="sample-agent", real_trading_enabled=False, sim_pnl=12,
                            name="PRIVATE_AGENT_NAME", api_key=secret)
        self.assertEqual(agent, "sample-agent")
        self.assertEqual(report["Trading reale (real_trading_enabled)"], "FALSE_ESPLICITO")
        self.assertEqual(report["Indicatori SIM"], "METRICA_SIM_PRESENTE_NON_PROVA_DI_MODALITA")
        self.assertNotIn(secret, str(report))
        self.assertNotIn("PRIVATE_AGENT_NAME", str(report))
        self.assertEqual(len(calls), 1)
        request, timeout = calls[0]
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)
        self.assertEqual(request.full_url, "https://api.simmer.markets/api/sdk/agents/me")
        self.assertEqual(timeout, 15)

        cases = [(True, "TRUE_ESPLICITO"), (None, "NULLO"), ("false", "TIPO_NON_BOOLEANO"),
                 (0, "TIPO_NON_BOOLEANO")]
        for flag, expected in cases:
            report, agent = run(agent_id="sample-agent", real_trading_enabled=flag)
            self.assertEqual(agent, "sample-agent")
            self.assertEqual(report["Esito"], "ID_DISPONIBILE_SOLO_LETTURA")
            self.assertEqual(report["Trading reale (real_trading_enabled)"], expected)
            self.assertEqual(report["Identificativo agente"], "PRESENTE_VALIDO")
        report, agent = run(agent_id="sample-agent", sim_pnl=0)
        self.assertEqual(report["Trading reale (real_trading_enabled)"], "CAMPO_ASSENTE")
        self.assertEqual(agent, "sample-agent")
        report, agent = run(agent_id="sample-agent", data={"agent_id": "other"})
        self.assertIsNone(agent)
        report, agent = run(data={"agent_id": "sample-agent", "real_trading_enabled": False})
        self.assertEqual(report["Struttura risposta"], "CAMPI_IN_INVOLUCRO_NON_DOCUMENTATO")
        self.assertIsNone(agent)
        report, agent = run(agent_id=secret, real_trading_enabled=False)
        self.assertEqual(report["Identificativo agente"], "NON_VALIDO")
        self.assertIsNone(agent)

        for raw in (b"<html>", b'{"real_trading_enabled":true,"real_trading_enabled":false}'):
            report, agent = lookup(secret, opener=fixture(raw))
            self.assertEqual(report["Struttura risposta"], "JSON_NON_VALIDO")
            self.assertIsNone(agent)

        for code, expected in ((401, "CHIAVE_RIFIUTATA"), (403, "ACCESSO_NEGATO"),
                               (429, "LIMITE_RICHIESTE"), (302, "NON_VERIFICATA")):
            def reject(request, timeout):
                raise HTTPError(request.full_url, code, secret, {}, None)
            report, agent = lookup(secret, opener=SimpleNamespace(open=reject))
            self.assertEqual(report["HTTP"], code)
            self.assertEqual(report["Autenticazione"], expected)
            self.assertNotIn(secret, str(report))
            self.assertIsNone(agent)
