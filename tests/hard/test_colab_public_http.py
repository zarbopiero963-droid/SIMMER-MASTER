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

    def test_core_status_two_keyless_reads_without_replaying_leaderboard(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        seen = []

        def upstream(method, url, headers, timeout, **_):
            self.assertNotIn("authorization", {k.lower() for k in headers})
            seen.append((method,url))
            return HttpResponse(200, {"content-type": "application/json"},
                                b'{"ok":true}' if url.endswith("/health")
                                else b'{"status":"ok","message":"not-retained"}')

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, verify, "core-status")
        self.assertEqual(seen, [
            ("GET","https://api.simmer.markets/api/sdk/health"),
            ("GET","https://api.simmer.markets/api/sdk/version-check?sdk_version=0.27.3"),
        ])
        self.assertEqual(result["status"],"PROVIDER_READ_OBSERVED")
        self.assertEqual(result["discovered"],2)
        self.assertEqual([o["tool"] for o in result["observations"]],
                         ["sm_get_health","sm_get_version_check"])
        for row in result["observations"]:
            self.assertRegex(row["receipt_sha256"],"^[a-f0-9]{64}$")
        self.assertNotIn("not-retained", json.dumps(result))
        self.assertEqual(result["hard_real_mcp_promoted"],0)

    def test_rejects_unreviewed_public_profile_before_network(self):
        helper = runpy.run_path(str(RUNNER))
        with patch("simmer_master.rest_reads._provider_https") as outbound:
            with self.assertRaises(ValueError):
                helper["run_public_http"]("b"*40, None, "portfolio")
            outbound.assert_not_called()

    def test_scoped_weather_skill_catalog_only_reads_the_public_route(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        seen = []

        def upstream(method, url, headers, timeout, **_):
            self.assertNotIn("authorization", {k.lower() for k in headers})
            seen.append((method,url))
            return HttpResponse(200, {"content-type": "application/json"},
                b'{"total":1,"skills":[{"id":"weather-one","category":"weather","description":"not-retained"}]}')

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, verify, "skills-weather")
        self.assertEqual(seen,[("GET","https://api.simmer.markets/api/sdk/skills?category=weather")])
        self.assertEqual(result["discovered"],1)
        self.assertEqual(result["status"],"PROVIDER_READ_OBSERVED")
        self.assertEqual(result["observations"][0]["tool"],"sm_skill_catalog")
        self.assertNotIn("not-retained",json.dumps(result))
        self.assertEqual(result["hard_real_mcp_promoted"],0)

    def test_supplemental_venue_has_exact_keyless_path_and_redacted_projection(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        seen = []

        def upstream(method, url, headers, timeout, **_):
            self.assertNotIn("authorization", {k.lower() for k in headers})
            seen.append((method,url))
            return HttpResponse(200, {"content-type":"application/json"},
                b'{"venue":"polymarket","trader_type":"agent","total_count":1,"entries":[{"trader_id":"not-exposed","is_agent":true,"total_trades":null,"total_pnl":null,"wallet_address":"never-keep"}]}')

        def check(result, tool, evidence, sha):
            body = verify(result, tool, evidence, sha)
            self.assertNotIn("never-keep", json.dumps(body))
            self.assertNotIn("not-exposed", json.dumps(body))
            fields = body["data"]["records"][0]["fields"]
            self.assertEqual(len(fields), 2)
            self.assertTrue(all(row["kind"] == "null" and row["value"] is None for row in fields))
            return body

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, check, "venue-polymarket")
        self.assertEqual(seen,[("GET","https://api.simmer.markets/api/leaderboard/polymarket?limit=1&trader_type=agent")])
        self.assertEqual(result["status"],"PROVIDER_READ_OBSERVED")
        self.assertEqual(result["observations"][0]["tool"],"sm_public_venue_leaderboard")

    def test_supplemental_sdk_leaderboard_validates_and_redacts(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        seen = []

        def upstream(method, url, headers, timeout, **_):
            self.assertNotIn("authorization", {k.lower() for k in headers})
            seen.append((method,url))
            return HttpResponse(200, {"content-type": "application/json"},
                b'{"total_agents":1,"entries":[{"id":"private-id","name":"private-name","status":"active","owner_wallet_address":"private-wallet","trades_count":2,"total_pnl":null}]}')

        def check(result, tool, evidence, sha):
            body = verify(result, tool, evidence, sha)
            self.assertNotIn("private-", json.dumps(body))
            metrics = {row["field_id"]: (row["kind"], row["value"]) for row in body["data"]["records"][0]["fields"]}
            self.assertEqual(metrics, {"trades_count": ("integer", 2), "total_pnl": ("null", None)})
            return body

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, check, "sdk-agents")
        self.assertEqual(seen, [("GET", "https://api.simmer.markets/api/leaderboard/sdk-agents?limit=1")])
        self.assertEqual(result["status"], "PROVIDER_READ_OBSERVED")
        self.assertEqual(result["observations"][0]["tool"], "sm_public_sdk_agent_leaderboard")

    def test_http_skills_rejects_default_transport_and_external_oauth(self):
        from hashlib import sha256
        from time import time
        from simmer_master.mcp.http import application
        from simmer_master.mcp.oauth import LocalGrant, OAuthGrant
        from simmer_master.rest_reads import SimmerRestReads
        tools = frozenset({"sm_skill_catalog"})
        local = LocalGrant(sha256(b"local-example").hexdigest(),int(time())+60,tools=tools)
        with self.assertRaisesRegex(ValueError,"explicit loopback"):
            application(port=8765,grant=local)
        async def unneeded(_):
            self.fail("No introspection on a rejected profile")
        oauth = OAuthGrant("https://issuer.example","https://resource.example/mcp","test",
                           unneeded,tools=tools)
        with self.assertRaisesRegex(ValueError,"health-only"):
            application(port=8765, grant=oauth,canonical_https_resource="https://resource.example/mcp",
                        reads=SimmerRestReads(skills_enabled=True))

    def test_notebook_only_accepts_pinned_skill_evidence_with_minimal_fields(self):
        cell = "".join(json.loads(NOTEBOOK.read_bytes())["cells"][-1]["source"])
        env = {}
        with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
            exec(compile(cell, "colab-public", "exec"), env)
        sha = "e8f5a97f95c961c5c66211f921163943eb514f4c"
        self.assertEqual(env["R32_SHA"],sha)
        record={"tool":"sm_skill_catalog","status":"PROVIDER_READ_OBSERVED",
                "receipt_sha256":"a"*64,"projection_sha256":"b"*64}
        report={"sha":sha,"mode":"public_mcp_http_read","transport":"streamable-http-loopback",
                "status":"PROVIDER_READ_OBSERVED","profile":"skills-weather","live_enabled":False,
                "sim_mutations_enabled":False,"hard_real_mcp_promoted":0,"discovered":1,"observations":[record]}
        check=env["valida_report_mcp_pubblico"]
        self.assertEqual(check(report,"skills-weather",sha),report)
        for wrong in (
            {**report,"observations":[{**record,"tool":"sm_get_health"}]},
            {**report,"observations":[{**record,"receipt_sha256":"a"}]},
            {**report,"observations":[{**record,"payload":"not-for-export"}]},
            {**report,"sha":"0"*40},
            {**report,"hard_real_mcp_promoted":False},
            {**report,"unexpected":"not-for-export"},
        ):
            with self.assertRaises(ValueError):
                check(wrong,"skills-weather",sha)


    def test_notebook_venue_uses_separately_qualified_exact_sha(self):
        cell = "".join(json.loads(NOTEBOOK.read_bytes())["cells"][-1]["source"])
        env = {}
        with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
            exec(compile(cell, "colab-public", "exec"), env)
        sha = "70acb0e2adf805c1790d570aee723718c542609d"
        self.assertEqual(env["VENUE_SHA"], sha)
        record = {"tool": "sm_public_venue_leaderboard", "status": "PROVIDER_READ_OBSERVED",
                  "receipt_sha256": "a"*64, "projection_sha256": "b"*64}
        report = {"sha":sha, "mode":"public_mcp_http_read", "transport":"streamable-http-loopback",
                  "status":"PROVIDER_READ_OBSERVED", "profile":"venue-polymarket", "live_enabled":False,
                  "sim_mutations_enabled":False,"hard_real_mcp_promoted":0,"discovered":1,"observations":[record]}
        check = env["valida_report_mcp_pubblico"]
        self.assertEqual(check(report, "venue-polymarket", sha), report)
        for wrong in (
            {**report, "sha":env["R32_SHA"]},
            {**report, "observations":[{**record, "metrics": {"total_pnl": None}}]},
            {**report, "observations":[{**record, "tool":"sm_leaderboards"}]},
        ):
            with self.assertRaises(ValueError):
                check(wrong, "venue-polymarket", sha)


    def test_notebook_sdk_agents_uses_qualified_exact_sha(self):
        cell = "".join(json.loads(NOTEBOOK.read_bytes())["cells"][-1]["source"])
        env = {}
        with patch("subprocess.run", side_effect=AssertionError("unexpected execution")):
            exec(compile(cell, "colab-public", "exec"), env)
        sha = "456e6e8c0e3a2da1963cd6222385a588da7faddd"
        self.assertEqual(env["SDK_AGENTS_SHA"], sha)
        record = {"tool": "sm_public_sdk_agent_leaderboard", "status": "PROVIDER_READ_OBSERVED",
                  "receipt_sha256": "a"*64, "projection_sha256": "b"*64}
        report = {"sha":sha, "mode":"public_mcp_http_read", "transport":"streamable-http-loopback",
                  "status":"PROVIDER_READ_OBSERVED", "profile":"sdk-agents", "live_enabled":False,
                  "sim_mutations_enabled":False,"hard_real_mcp_promoted":0,"discovered":1,"observations":[record]}
        check = env["valida_report_mcp_pubblico"]
        self.assertEqual(check(report, "sdk-agents", sha), report)
        for invalid in (
            {**report, "sha":env["VENUE_SHA"]},
            {**report, "observations":[{**record, "identity":"not-exportable"}]},
            {**report, "observations":[{**record, "tool":"sm_leaderboards"}]},
        ):
            with self.assertRaises(ValueError):
                check(invalid, "sdk-agents", sha)

    def test_featured_weather_is_a_keyless_untyped_observation_only(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        seen = []

        def upstream(method, url, headers, timeout, **_):
            self.assertNotIn("authorization", {k.lower() for k in headers})
            seen.append((method, url))
            return HttpResponse(200, {"content-type": "application/json"},
                                b'{"skill_md_body":"never-return-content","private":"never-return-any-field"}')

        def verify_minimum(result, tool, evidence, sha):
            result = verify(result, tool, evidence, sha)
            data = result["data"]
            self.assertEqual(data["schema_id"], "public-featured-skill-untyped-observation-v1")
            self.assertEqual(data["records"][0]["fields"][0]["value"], True)
            self.assertNotIn("never-return", json.dumps(result))
            return result

        with patch("simmer_master.rest_reads._provider_https", side_effect=upstream):
            result = helper["run_public_http"]("a"*40, verify_minimum, "featured-weather")
        self.assertEqual(seen, [("GET", "https://api.simmer.markets/api/sdk/skills/featured?category=weather")])
        self.assertEqual(result["status"], "PROVIDER_READ_OBSERVED")
        self.assertEqual(result["hard_real_mcp_promoted"], 0)

    def test_featured_weather_empty_untyped_object_is_not_observed(self):
        from simmer_master.rest_reads import HttpResponse
        helper = runpy.run_path(str(RUNNER))
        verify = runpy.run_path(str(RUNNER.with_name("check_lab.py")))["verify_response"]
        with patch("simmer_master.rest_reads._provider_https",
                   return_value=HttpResponse(200, {"content-type": "application/json"}, b'{}')):
            report = helper["run_public_http"]("a"*40, verify, "featured-weather")
        self.assertEqual(report["status"], "PROVIDER_OBSERVATION_FAILED")
        self.assertEqual(report["observations"][0]["code"], "SCHEMA_MISMATCH")

    def test_featured_weather_native_boundary_denies_alternate_or_missing_category(self):
        from simmer_master.policy import PolicyViolation, require_read
        from simmer_master.rest_reads import _provider_https
        path = "/api/sdk/skills/featured"
        with self.assertRaises(PolicyViolation):
            require_read("GET", path, {"category":"weather"})
        with self.assertRaises(PolicyViolation):
            require_read("GET", path, {"category":"trading"}, catalog=True)
        for query in ("", "?category=trading", "?category=weather&category=weather"):
            with self.assertRaises(PolicyViolation):
                _provider_https("GET", "https://api.simmer.markets" + path + query, {}, 1, catalog=True)
