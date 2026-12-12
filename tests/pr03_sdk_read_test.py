"""SDK 0.27.3 pinned source and guarded methods, zero network or credentials."""
import json
import os
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from simmer_master.adapters.sdk_read import (
    OfflineSdkReadGuard, SDKGuardError, verify_pinned_contract,
)

from simmer_master.rest_reads import HttpResponse, SimmerRestReads

SDIST_SETTING = os.environ.get("SIMMER_SDK_SDIST")
SDIST = Path(SDIST_SETTING).resolve() if SDIST_SETTING else None

@unittest.skipUnless(SDIST is not None, "Pinned SDK archive required; set SIMMER_SDK_SDIST. Not PASS.")
class SDKReadParity(unittest.TestCase):
    def test_exact_published_sdist_and_contract(self):
        facts = verify_pinned_contract(SDIST)
        self.assertEqual(facts["sdk_version"], "0.27.3")
        self.assertFalse(facts["standalone_sdk_readonly_is_mutation_fence"])
        self.assertEqual(facts["constructor_full_sdk"], "NOT_RUN")
        self.assertEqual(facts["new_mcp_tools"], 0)

    def test_readonly_and_briefing_method_parity_with_no_network(self):
        fixture = {"checked_at": "2026-12-03T00:00:00Z", "venues": {"sim": {}},
                   "triggered_risk_alerts": [{"triggered": True}]}
        with patch.object(socket.socket, "connect", side_effect=AssertionError("egress")), \
             patch.dict(os.environ, {"SIMMER_API_KEY":"fixture-env-rejected",
                                     "WALLET_PRIVATE_KEY":"fixture-env-denied",
                                     "OWS_WALLET":"fixture-env-denied"}):
            guard = OfflineSdkReadGuard(SDIST, fixture)
            result = guard.briefing(since="2026-12-03T00:00:00Z")
        self.assertEqual(guard.calls, (("GET", "/api/sdk/briefing",
                          {"since":"2026-12-03T00:00:00Z"}),))
        self.assertEqual(result, fixture)
        result["venues"].clear()
        self.assertIn("sim", guard.briefing()["venues"])

    def test_rest_and_sdk_briefing_select_same_query_and_observed_sim_values(self):
        stamp = "2026-12-03T00:00:00Z"
        raw = {"checked_at": stamp, "opportunities": {}, "performance": {},
               "venues": {"sim": {"currency":"SIM", "balance":12, "positions_count":1}}}
        calls = []
        def transport(method, url, headers, timeout):
            target = urlsplit(url)
            calls.append((method, target.path, dict(parse_qsl(target.query))))
            payload = ({"agent_id":"fixture-only", "real_trading_enabled":False}
                       if target.path.endswith("/agents/me") else raw)
            return HttpResponse(200, {"Content-Type":"application/json"}, json.dumps(payload).encode())
        sdk = OfflineSdkReadGuard(SDIST, raw)
        sdk_read = sdk.briefing(since=stamp)
        rest = SimmerRestReads(
            "adapter-fixture", authorised_sim_agent_id="fixture-only", transport=transport,
        ).briefing(since=stamp)
        self.assertEqual(calls[-1], sdk.calls[-1])
        self.assertEqual(rest["checked_at"], sdk_read["checked_at"])
        self.assertEqual(rest["sim"]["balance"], str(sdk_read["venues"]["sim"]["balance"]))
        self.assertEqual(rest["sim"]["positions_count"], sdk_read["venues"]["sim"]["positions_count"])

    def test_rejects_all_unapproved_methods_routes_queries_without_transport(self):
        guard = OfflineSdkReadGuard(SDIST, {})
        for method, path, query in [
            ("POST", "/api/sdk/trade", None),
            ("POST", "/api/sdk/markets/import", None),
            ("DELETE", "/api/sdk/risk-alerts", None),
            ("GET", "https://other.invalid/api/sdk/briefing", None),
            ("GET", "/api/sdk/wallet/positions", None),
            ("GET", "/api/sdk/briefing", {"venue":"sim"}),
            ("GET", "/api/sdk/briefing", {"skill_versions":"ignored"}),
            ("GET", "/api/sdk/briefing", {"since":"bad"}),
        ]:
            with self.subTest(method=method, path=path, query=query), self.assertRaises(SDKGuardError):
                guard._dispatch(method, path, params=query)
        self.assertEqual(guard.calls, ())
        with self.assertRaises(SDKGuardError):
            guard.briefing(since={"venue":"invalid"})

    def test_rejects_unpinned_file_before_any_extraction(self):
        with self.assertRaisesRegex(SDKGuardError, "does not match"):
            verify_pinned_contract(Path(__file__))

    def test_fixture_calls_list_is_immutable(self):
        guard = OfflineSdkReadGuard(SDIST, {})
        guard.briefing(since="2026-12-03T00:00:00Z")
        with self.assertRaises(TypeError):
            guard.calls[0][2]["since"] = "invalid"


@unittest.skipUnless(os.environ.get("SIMMER_SDK_RUNTIME_TEST") == "1", "SDK runtime verification explicitly enabled in CI")
class InstalledSdkParity(unittest.TestCase):
    def setUp(self):
        from simmer_master.adapters.sdk_read import GuardedSdkBriefing
        self.guard = GuardedSdkBriefing
        self.calls = []
        self.checked = "2026-12-03T00:00:00Z"
        self.payload = {
            "checked_at": self.checked, "performance": {}, "opportunities": {},
            "venues": {"sim": {"currency": "SIM", "balance": 12, "positions_count": 1}},
            "triggered_risk_alerts": [{"triggered": True}],
            "skill_updates": [{"arbitrary": "untrusted upstream data"}],
        }

    def transport(self, method, url, headers, timeout):
        target = urlsplit(url)
        self.calls.append((method, target.path, dict(parse_qsl(target.query))))
        data = ({"agent_id": "test-agent", "real_trading_enabled": False}
                if target.path.endswith("/agents/me") else self.payload)
        return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(data).encode())

    def adapter(self, **kwargs):
        return SimmerRestReads("fixture-pr03", authorised_sim_agent_id="test-agent",
                               transport=self.transport, **kwargs)

    def test_installed_constructor_and_briefing_match_rest_without_network(self):
        from contextlib import redirect_stdout
        from io import StringIO
        stdout = StringIO()
        with patch.object(socket.socket, "connect", side_effect=AssertionError("unexpected egress")), \
                patch.dict(os.environ, {"WALLET_PRIVATE_KEY": "fixture-only", "OWS_WALLET": "fixture-only",
                                        "SIMMER_API_URL": "https://not-provider.invalid"}), redirect_stdout(stdout):
            guarded = self.guard(SDIST, self.adapter())
            self.assertEqual(self.calls, [])
            actual = guarded.briefing(since=self.checked)
            observed = list(self.calls)
            self.calls.clear()
            self.assertEqual(actual, self.adapter().briefing(since=self.checked))
            self.assertEqual(observed, self.calls)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(observed, [("GET", "/api/sdk/agents/me", {}),
                                    ("GET", "/api/sdk/briefing", {"since": self.checked})])

    def test_guard_does_not_fallback_after_provider_rate_limit(self):
        from simmer_master.rest_reads import ProviderError
        def rate_limit(method, url, headers, timeout):
            if urlsplit(url).path.endswith("/briefing"):
                self.calls.append(("limited",))
                return HttpResponse(429, {"Retry-After": "9"}, b"")
            return self.transport(method, url, headers, timeout)
        reads = SimmerRestReads("fixture-pr03", authorised_sim_agent_id="test-agent", transport=rate_limit)
        with self.assertRaises(ProviderError) as error:
            self.guard(SDIST, reads).briefing()
        self.assertEqual((error.exception.code, error.exception.retry_after_ms), ("RATE_LIMITED", 9000))
        self.assertEqual(len(self.calls), 2)

    def test_provider_effect_boundary_applies_to_pinned_sdk(self):
        from simmer_master.rest_reads import ProviderError
        with patch("simmer_master.rest_reads._provider_https") as outbound:
            reads = SimmerRestReads("fixture-pr03", authorised_sim_agent_id="test-agent")
            guard = self.guard(SDIST, reads)
            for call in (guard.briefing, lambda: guard._dispatch("GET", "/api/sdk/briefing", {}, {})):
                with self.assertRaises(ProviderError) as error:
                    call()
                self.assertEqual(error.exception.code, "BLOCKED_PROVIDER_CONTRACT")
            outbound.assert_not_called()

    def test_no_provider_request_when_identity_not_authorized(self):
        from simmer_master.rest_reads import ProviderError
        with self.assertRaises(ProviderError) as error:
            self.guard(SDIST, SimmerRestReads(transport=self.transport)).briefing()
        self.assertEqual(error.exception.code, "BLOCKED_AUTHORIZATION")
        self.assertEqual(self.calls, [])

    def test_scope_and_invalid_parameters_fail_closed_without_provider_request(self):
        from simmer_master.rest_reads import ProviderError
        guard = self.guard(SDIST, self.adapter())
        with self.assertRaises(ProviderError):
            guard.briefing(since="not a date")
        for method, route, params in [
            ("POST", "/api/sdk/briefing", {}),
            ("GET", "/api/sdk/markets/import", {}),
            ("GET", "/api/sdk/briefing", {"venue": "real"}),
        ]:
            with self.assertRaises(SDKGuardError):
                guard._dispatch(method, route, params, {})
        self.assertEqual(self.calls, [])

    def test_new_adapter_recovers_after_timeout_without_replaying(self):
        from simmer_master.rest_reads import ProviderError
        def timeout(method, url, headers, budget):
            if urlsplit(url).path.endswith("/briefing"):
                self.calls.append(("timed_out",))
                raise TimeoutError
            return self.transport(method, url, headers, budget)
        reads = SimmerRestReads("fixture-pr03", authorised_sim_agent_id="test-agent", transport=timeout)
        with self.assertRaises(ProviderError) as error:
            self.guard(SDIST, reads).briefing()
        self.assertEqual(error.exception.code, "TIMEOUT")
        self.assertEqual(len(self.calls), 2)
        self.calls.clear()
        self.assertEqual(self.guard(SDIST, self.adapter()).briefing()["sim"]["balance"], "12")
        self.assertEqual(len(self.calls), 2)

    def test_native_stdio_restarts_pinned_diagnostic_after_child_sigkill(self):
        import select
        import signal
        import subprocess
        import sys
        import tempfile
        from time import monotonic

        from jsonschema import Draft202012Validator

        # Dependency import can do a loopback IPv6 capability probe. Watch
        # gateway bootstrap and everything after it, not Python packaging.
        harness = r"""
import requests
import runpy
import sys

def stop(reason):
    print("OFFLINE_RESTART_GUARD:" + reason, file=sys.stderr, flush=True)
    raise SystemExit(90)

def audit(event, _):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo",
                 "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto",
                 "subprocess.Popen", "os.exec", "os.system", "os.posix_spawn"}:
        stop(event)

def profile(frame, event, _):
    if event != "call" or not frame.f_globals.get("__name__", "").startswith("simmer_sdk."):
        return
    name = frame.f_code.co_name
    if name in {"_process_risk_alerts", "_validate_and_set_wallet"} or (
        name == "__init__" and type(frame.f_locals.get("self")).__name__ == "SimmerClient"
    ):
        stop(name)

sys.addaudithook(audit)
sys.setprofile(profile)
sys.argv[0] = "simmer_master.mcp_stdio"
runpy.run_module("simmer_master.mcp_stdio", run_name="__main__")
"""

        def exercise(command, root, env, crash):
            with subprocess.Popen(command, cwd=root, env=env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
                pending = bytearray()

                def send(method, params=None, request_id=None):
                    msg = {"jsonrpc": "2.0", "method": method}
                    if params is not None:
                        msg["params"] = params
                    if request_id is not None:
                        msg["id"] = request_id
                    proc.stdin.write(json.dumps(msg).encode("utf-8") + b"\n")
                    proc.stdin.flush()
                    if request_id is None:
                        return None
                    deadline = monotonic() + 10
                    while True:
                        if b"\n" in pending:
                            line, _, rest = pending.partition(b"\n")
                            pending[:] = rest
                            parsed = json.loads(line)
                            if parsed.get("id") != request_id:
                                continue
                            self.assertNotIn("error", parsed, parsed)
                            return parsed["result"]
                        wait = max(0, deadline - monotonic())
                        self.assertTrue(select.select([proc.stdout], [], [], wait)[0],
                                        "bounded MCP response timeout")
                        block = os.read(proc.stdout.fileno(), 8192)
                        self.assertTrue(block, "MCP child closed stdout before response")
                        pending.extend(block)
                        self.assertLessEqual(len(pending), 1024 * 1024, "MCP response too large")

                try:
                    send("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                        "clientInfo": {"name": "offline-restart-test", "version": "1"}}, 1)
                    send("notifications/initialized")
                    tools = send("tools/list", {}, 2)["tools"]
                    tool = next(t for t in tools if t["name"] == "sm_sdk_adapter_status")
                    result = send("tools/call", {"name": tool["name"], "arguments": {}}, 3)
                    self.assertFalse(result.get("isError"), result)
                    report = result["structuredContent"]
                    Draft202012Validator(tool["outputSchema"]).validate(report)
                    self.assertEqual(report["data"]["configured_guard"], "INITIALIZED_LOCAL_ONLY")
                    self.assertEqual(report["data"]["observed_provider_sdk_execution"], "NOT_RUN")
                    self.assertEqual(report["data"]["observed_provider_parity"], "NOT_RUN")
                    self.assertIsNone(proc.poll(), "child must still be running after diagnostic")
                    if crash:
                        proc.kill()  # only this disposable subprocess; SIGKILL on Linux
                    proc.stdin.close()
                    proc.stdin = None
                    _, errors = proc.communicate(timeout=10)
                    self.assertEqual(proc.returncode, -signal.SIGKILL if crash else 0, errors)
                    self.assertNotIn(b"OFFLINE_RESTART_GUARD:", errors)
                    return report["evidence_ref"]
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait(timeout=10)

        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            receipts = root / "receipts"
            env = {"HOME": work, "PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"}
            if "PYTHONPATH" in os.environ:  # targeted public dependency directory in CI
                env["PYTHONPATH"] = os.environ["PYTHONPATH"]
            command = [sys.executable, "-c", harness, "--evidence-dir", str(receipts),
                       "--build-sha", "1" * 40, "--pinned-sdk-sdist", str(SDIST),
                       "--sdk-adapter-status"]
            first = exercise(command, root, env, crash=True)
            self.assertEqual(list(receipts.iterdir()), [])
            self.assertEqual(exercise(command, root, env, crash=False), first)
            self.assertEqual(list(receipts.iterdir()), [])
