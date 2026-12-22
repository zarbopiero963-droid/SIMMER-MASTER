"""Offline tests for the SDK / MCP interface certification (RO-PAR-03, RO-PAR-04).

No network and no official package: the SDK and MCP runners are replaced by
doubles that return documents in the same shapes the official interfaces return.
"""
import copy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from provider_certification import cert_interfaces
from provider_certification.cert_interfaces import certify_interfaces, rest_reads, run_sdk
from provider_certification.cert_read_only import Context
from provider_certification.evidence import EvidenceLog
from provider_certification.fakes import KEY, PIN, FakeReads, World
from provider_certification.provider import ReadOnlyProvider
from provider_certification.safety import CertificationRefused, Redactor
from simmer_master.credentials import SimmerCredentials

TOOLS = [{"name": "get_portfolio", "readOnly": True}, {"name": "get_positions", "readOnly": True},
         {"name": "simmer_get_markets", "readOnly": True},
         {"name": "simmer_trade", "readOnly": False}, {"name": "simmer_cancel_order", "readOnly": False}]


class InterfaceCertificationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = Path(directory.name) / "evidence"
        self.world = World()
        self.world.positions[("m-x", "yes")] = 4
        self.log = EvidenceLog(self.out, redactor=Redactor([KEY]), meta={"mode": "read-only"})
        self.ctx = Context(provider=ReadOnlyProvider(KEY, transport=self.world.transport()),
                           reads=FakeReads(self.world), pin=PIN, api_key=KEY, log=self.log)
        self.credentials = SimmerCredentials(KEY, PIN)
        self.rest = rest_reads(ReadOnlyProvider(KEY, transport=self.world.transport()))
        self.world.gets.clear()

    def sdk(self, document):
        calls = []

        def runner(python, credentials):
            calls.append((python, credentials))
            return document
        return runner, calls

    def certify(self, *, sdk=None, mcp=None, sdk_runner=None, mcp_runner=None):
        kwargs = {"credentials": self.credentials}
        if sdk is not None or sdk_runner is not None:
            kwargs["sdk_python"] = "/isolated/sdk/bin/python"
            kwargs["sdk_runner"] = sdk_runner or (lambda python, credentials: sdk)
        if mcp is not None or mcp_runner is not None:
            kwargs["mcp_command"] = ["node", "/isolated/mcp-server.js"]
            kwargs["mcp_runner"] = mcp_runner or (lambda command, credentials: mcp)
        return certify_interfaces(self.ctx, **kwargs)

    def entries(self):
        return {e["case_id"]: e for e in map(json.loads, (self.out / "evidence.jsonl").read_text().splitlines())}

    def mcp_doc(self, **overrides):
        doc = {"server": {"name": "simmer", "version": "3.5.14"}, "tools": copy.deepcopy(TOOLS),
               "portfolio": copy.deepcopy(self.rest["portfolio"]),
               "positions": copy.deepcopy(self.rest["positions"]),
               "markets": copy.deepcopy(self.rest["markets"])}
        doc.update(overrides)
        return doc

    def test_equal_reads_pass_and_keep_no_secret(self):
        runner, calls = self.sdk(dict(copy.deepcopy(self.rest), version="0.27.3"))
        results = self.certify(sdk_runner=runner, mcp=self.mcp_doc())
        self.assertEqual((results["RO-PAR-03"], results["RO-PAR-04"]), ("PASS", "PASS"))
        self.assertEqual(calls[0][0], "/isolated/sdk/bin/python")
        self.assertEqual(self.world.posts, [])
        text = (self.out / "evidence.jsonl").read_text()
        self.assertNotIn(KEY, text)
        entries = self.entries()
        self.assertEqual(entries["RO-PAR-03"]["evidence"]["sdk_version"], "0.27.3")
        self.assertIn("identity", entries["RO-PAR-03"]["evidence"]["not_available"])
        self.assertEqual(set(entries["RO-PAR-04"]["evidence"]["not_available"]), {"trades", "settings", "identity"})

    def test_rest_reference_reads_are_the_allowlisted_gets_only(self):
        self.certify()
        self.assertEqual(sorted(self.world.gets), sorted(["/api/sdk/portfolio", "/api/sdk/positions",
                                                           "/api/sdk/trades", "/api/sdk/markets",
                                                           "/api/sdk/settings"]))

    def test_without_interfaces_both_cases_are_not_run(self):
        results = self.certify()
        self.assertEqual((results["RO-PAR-03"], results["RO-PAR-04"]), ("NOT_RUN", "NOT_RUN"))

    def test_any_different_field_fails(self):
        for field, mutate in (
                ("portfolio", lambda d: d["portfolio"]["sim"].__setitem__("balance", 1.0)),
                ("positions", lambda d: d["positions"].__setitem__("positions", [])),
                ("trades", lambda d: d["trades"]["trades"].pop()),
                ("markets", lambda d: d["markets"]["markets"].reverse()),
                ("settings", lambda d: d["settings"].__setitem__("sdk_real_trading_enabled", True))):
            with self.subTest(field=field):
                document = copy.deepcopy(self.rest)
                mutate(document)
                rows, verdict = cert_interfaces.compare(
                    self.rest, document, ("portfolio", "positions", "trades", "markets", "settings"))
                self.assertEqual(verdict, "FAIL")
                self.assertEqual(rows[field]["result"], "DIFFERENT")

    def test_missing_or_malformed_documents_never_compare_equal(self):
        fields = ("portfolio", "positions", "trades", "markets", "settings")
        for document in ({}, {k: {} for k in fields}, {k: {"positions": "x", "trades": None, "markets": [1]}
                                                        for k in fields}):
            rows, verdict = cert_interfaces.compare(document, copy.deepcopy(document), fields)
            self.assertEqual(verdict, "FAIL")
            self.assertEqual({r["result"] for r in rows.values()}, {"DIFFERENT"})

    def test_every_required_field_must_be_present_and_valid(self):
        # Review B3: a missing or malformed value on BOTH sides never compares equal.
        cases = {
            "markets": [lambda d: d["markets"]["markets"][0].pop("current_probability"),
                        lambda d: d["markets"]["markets"][0].__setitem__("current_probability", "bad"),
                        lambda d: d["markets"]["markets"][0].pop("id")],
            "positions": [lambda d: d["positions"]["positions"][0].__setitem__("shares_yes", "x"),
                          lambda d: d["positions"]["positions"][0].pop("shares_no"),
                          lambda d: d["positions"]["positions"][0].pop("market_id"),
                          lambda d: d["positions"]["positions"][0].__setitem__("venue", "")],
            "trades": [lambda d: d["trades"]["trades"][0].pop("id"),
                       lambda d: d["trades"]["trades"][0].__setitem__("id", None)],
            "settings": [lambda d: d["settings"].__setitem__("sdk_real_trading_enabled", "false"),
                         lambda d: d["settings"].__setitem__("trading_paused", None),
                         lambda d: d["settings"].__setitem__("sdk_daily_limit", "500")],
        }
        for field, mutations in cases.items():
            for i, mutate in enumerate(mutations):
                with self.subTest(field=field, case=i):
                    a, b = copy.deepcopy(self.rest), copy.deepcopy(self.rest)
                    mutate(a)
                    mutate(b)
                    rows, verdict = cert_interfaces.compare(a, b, (field,))
                    self.assertEqual((rows[field]["result"], verdict), ("DIFFERENT", "FAIL"))

    def test_partial_portfolio_bucket_or_settings_never_equal(self):
        document = copy.deepcopy(self.rest)
        del document["portfolio"]["sim"]["balance"]
        del document["settings"]["trading_paused"]
        rows, _ = cert_interfaces.compare(document, copy.deepcopy(document), ("portfolio", "settings"))
        self.assertEqual((rows["portfolio"]["result"], rows["settings"]["result"]), ("DIFFERENT", "DIFFERENT"))

    def test_numeric_representation_is_normalised(self):
        document = copy.deepcopy(self.rest)
        for row in document["positions"]["positions"]:
            row["shares_yes"] = int(row["shares_yes"])
        rows, verdict = cert_interfaces.compare(self.rest, document, ("positions",))
        self.assertEqual(verdict, "PASS")

    def test_quote_drift_is_not_verifiable_never_pass(self):
        document = copy.deepcopy(self.rest)
        document["markets"]["markets"][0]["current_probability"] = 0.99
        results = self.certify(sdk=document)
        self.assertEqual(results["RO-PAR-03"], "NOT_VERIFIABLE")
        self.assertEqual(self.entries()["RO-PAR-03"]["evidence"]["fields"]["markets"]["result"], "QUOTE_DRIFT")

    def test_runner_refusal_is_blocked(self):
        def refuse(*args):
            raise CertificationRefused("SDK_UNAVAILABLE")

        def refuse_mcp(*args):
            raise CertificationRefused("MCP_UNAVAILABLE")
        results = self.certify(sdk_runner=refuse, mcp_runner=refuse_mcp)
        self.assertEqual((results["RO-PAR-03"], results["RO-PAR-04"]), ("BLOCKED", "BLOCKED"))
        self.assertEqual(self.entries()["RO-PAR-04"]["note"], "MCP_UNAVAILABLE")

    def test_rest_reference_refused_blocks_both(self):
        self.world.status_override["/api/sdk/trades"] = 503
        runner, calls = self.sdk({})
        results = self.certify(sdk_runner=runner, mcp=self.mcp_doc())
        self.assertEqual((results["RO-PAR-03"], results["RO-PAR-04"]), ("BLOCKED", "BLOCKED"))
        self.assertEqual(calls, [])

    def test_mcp_write_tool_not_marked_as_writing_fails(self):
        for flag in (True, None):
            with self.subTest(readOnly=flag):
                tools = copy.deepcopy(TOOLS)
                tools[3]["readOnly"] = flag
                self.log.results.pop("RO-PAR-04", None)
                results = self.certify(mcp=self.mcp_doc(tools=tools))
                self.assertEqual(results["RO-PAR-04"], "FAIL")

    def test_mcp_tool_error_fails(self):
        results = self.certify(mcp=self.mcp_doc(positions={"_error": "TOOL_ERROR"}))
        self.assertEqual(results["RO-PAR-04"], "FAIL")
        self.assertEqual(self.entries()["RO-PAR-04"]["evidence"]["fields"]["positions"]["result"], "ERROR")

    def test_mcp_allowlist_has_no_write_tool(self):
        self.assertFalse(cert_interfaces.MCP_READ_TOOLS & cert_interfaces.MCP_WRITE_TOOLS)
        self.assertNotIn("simmer_trade", cert_interfaces.MCP_READ_TOOLS)

    def test_not_verifiable_case_can_never_be_recorded_pass(self):
        with self.assertRaises(ValueError):
            self.log.record("C01-NV-01", "PASS")


class RunSdkTests(unittest.TestCase):
    credentials = SimmerCredentials(KEY, PIN)

    def test_isolated_interpreter_and_minimal_environment(self):
        seen = {}

        def runner(argv, **kwargs):
            seen.update(argv=argv, **kwargs)
            return SimpleNamespace(returncode=0, stdout='{"version": "0.27.3"}')
        self.assertEqual(run_sdk("/sdk/python", self.credentials, runner=runner), {"version": "0.27.3"})
        self.assertEqual(seen["argv"][:3], ["/sdk/python", "-I", "-c"])
        self.assertIn("SimmerClient.readonly(", seen["argv"][3])
        self.assertEqual(set(seen["env"]), {"PATH", "SIMMER_API_KEY", "SIMMER_AGENT_ID"})
        self.assertEqual(seen["env"]["SIMMER_API_KEY"], KEY)

    def test_failures_are_fixed_codes(self):
        for result, code in ((SimpleNamespace(returncode=1, stdout=KEY), "SDK_UNAVAILABLE"),
                             (SimpleNamespace(returncode=0, stdout="not json " + KEY), "SDK_CONTRACT"),
                             (subprocess.TimeoutExpired("python", 1), "SDK_UNAVAILABLE")):
            def runner(argv, result=result, **kwargs):
                if isinstance(result, Exception):
                    raise result
                return result
            with self.subTest(code=code), self.assertRaises(CertificationRefused) as ctx:
                run_sdk("/sdk/python", self.credentials, runner=runner)
            self.assertEqual(ctx.exception.code, code)
            self.assertNotIn(KEY, str(ctx.exception))

    def test_sdk_script_uses_only_readonly_client_calls(self):
        script = cert_interfaces.SDK_SCRIPT
        for forbidden in ("trade(", "cancel", "redeem", "set_settings", "update_settings", "register"):
            self.assertNotIn(forbidden, script)


class McpAllowlistDefenceTests(unittest.TestCase):
    """FU-100-T: the in-session allowlist refuses any tool outside the read set."""

    def test_a_call_outside_the_allowlist_is_refused_before_it_is_sent(self):
        from contextlib import asynccontextmanager
        from unittest.mock import patch
        import mcp
        import mcp.client.stdio
        called = []

        @asynccontextmanager
        async def fake_stdio(params):
            yield None, None

        class FakeSession:
            def __init__(self, read, write):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def initialize(self):
                return SimpleNamespace(server_info=SimpleNamespace(name="fake", version="0"))

            async def list_tools(self):
                return SimpleNamespace(tools=[SimpleNamespace(name=t["name"], annotations=None) for t in TOOLS])

            async def call_tool(self, tool, args):
                called.append(tool)
                raise AssertionError("no tool may be called")

        credentials = SimpleNamespace(child_env=lambda: {})
        with patch.object(mcp.client.stdio, "stdio_client", fake_stdio), \
             patch.object(mcp, "ClientSession", FakeSession), \
             patch.object(cert_interfaces, "MCP_READ_TOOLS", frozenset()):
            with self.assertRaises(CertificationRefused) as raised:
                cert_interfaces.run_mcp(["fake-server"], credentials, timeout=5)
        self.assertEqual(raised.exception.code, "MCP_TOOL_NOT_ALLOWLISTED")
        self.assertEqual(called, [])


if __name__ == "__main__":
    unittest.main()
