import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import anyio
import httpx

from simmer_master.rest_reads import _read_with_deadline, SimmerRestReads, ProviderError


class Body(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    async def __aiter__(self):
        for delay, chunk in self.chunks:
            await anyio.sleep(delay)
            yield chunk

    async def aclose(self):
        self.closed = True


class ReviewRegressions(unittest.TestCase):
    def exchange(self, body, *, status=200, delay=0, status_only=False, timeout=1):
        asynchronous_client = httpx.AsyncClient
        requests = []

        async def handler(request):
            requests.append(request)
            await anyio.sleep(delay)
            return httpx.Response(status, content=None, stream=body)

        def client(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            return asynchronous_client(transport=httpx.MockTransport(handler), **kwargs)

        with patch("simmer_master.rest_reads.httpx.AsyncClient", side_effect=client):
            return anyio.run(
                _read_with_deadline, "GET", "https://api.simmer.markets/api/sdk/health",
                {}, timeout, None, status_only,
            )

    def test_route_and_target_share_one_application_policy_decision(self):
        from simmer_master import policy
        from simmer_master.rest_reads import HttpResponse

        client = SimmerRestReads(transport=lambda *args: HttpResponse(200, {}, b""))
        with patch.object(policy, "require_read", wraps=policy.require_read) as check:
            self.assertEqual(client.health()["http_status"], 200)
        check.assert_called_once_with("GET", "/api/sdk/health", {}, catalog=False,
                                      portfolio=False, risk=False, events=False, skills=False)

    def test_wire_policy_checks_parsed_event_and_skill_filters_once(self):
        from simmer_master import policy, rest_reads

        cases = (
            ("/api/sdk/alerts?include_triggered=true", {"include_triggered": "true"}, {"events": True}),
            ("/api/sdk/alerts/triggered?hours=17", {"hours": "17"}, {"events": True}),
            ("/api/sdk/webhooks", {}, {"events": True}),
            ("/api/sdk/skills?category=weather", {"category": "weather"}, {"skills": True}),
        )
        for path, query, flags in cases:
            with self.subTest(path=path), \
                    patch.object(rest_reads, "require_read", wraps=policy.require_read) as check, \
                    patch.object(rest_reads, "_read_with_deadline") as send:
                rest_reads._provider_https("GET", policy.PROVIDER_ORIGIN + path, {}, 1, **flags)
                check.assert_called_once()
                self.assertEqual(check.call_args.args[2], query)
                send.assert_awaited_once()

    def test_wire_policy_denies_invalid_events_skills_and_public_credentials(self):
        from simmer_master import policy, rest_reads

        cases = (
            ("/api/sdk/alerts?include_triggered=true&include_triggered=false", {}, {"events": True}),
            ("/api/sdk/alerts/triggered?hours=0", {}, {"events": True}),
            ("/api/sdk/webhooks?limit=1", {}, {"events": True}),
            ("/api/sdk/skills?category=private", {}, {"skills": True}),
            ("/api/sdk/skills?category=weather", {"Authorization": "Bearer fixture"}, {"skills": True}),
            ("/api/sdk/skills/featured?category=trading", {}, {"catalog": True}),
        )
        for path, headers, flags in cases:
            with self.subTest(path=path), patch.object(rest_reads, "_read_with_deadline") as send:
                with self.assertRaises(policy.PolicyViolation):
                    rest_reads._provider_https("GET", policy.PROVIDER_ORIGIN + path, headers, 1, **flags)
                send.assert_not_awaited()

    def test_deadline_cancels_stream_and_closes_response(self):
        body = Body([(0, b"a"), (.025, b"b"), (.025, b"c"), (.025, b"d")])
        with self.assertRaises(TimeoutError):
            self.exchange(body, timeout=.06)
        self.assertTrue(body.closed)

    def test_deadline_covers_headers_and_maps_to_client_timeout(self):
        with self.assertRaises(TimeoutError):
            self.exchange(Body([]), delay=.1, timeout=.025)
        with patch("simmer_master.rest_reads._read_with_deadline", side_effect=TimeoutError):
            with self.assertRaises(ProviderError) as error:
                SimmerRestReads().health()
        self.assertEqual(error.exception.code, "TIMEOUT")

    def test_bounded_body_and_status_only(self):
        body = Body([(0, b"ab"), (0, b"cd")])
        with patch("simmer_master.rest_reads._MAX_BODY", 2):
            self.assertEqual(self.exchange(body).body, b"abc")
        self.assertTrue(body.closed)
        self.assertEqual(self.exchange(Body([(10, b"not read")]), status_only=True).body, b"")

    def test_scan_classifies_renamed_destination_as_added(self):
        script = Path(__file__).resolve().parents[1] / "scripts" / "pr02_scan_delta.py"
        with patch("subprocess.check_output", side_effect=[b"new-name.txt\0", b"fixture"]) as git:
            runpy.run_path(str(script))
        self.assertIn("--no-renames", git.call_args_list[0].args[0])
        self.assertIn("HEAD:new-name.txt", git.call_args_list[1].args[0])

    def test_native_trace_maps_structured_transport_causes_without_disclosing_text(self):
        import socket
        import ssl

        original = httpx.AsyncClient
        fixtures = (
            ("connection.connect_tcp", socket.gaierror(-2, "private host"), "DNS"),
            ("connection.connect_tcp", ConnectionRefusedError("private peer"), "TCP"),
            ("connection.connect_tcp", RuntimeError("dns-text-is-not-proof"), "DNS_OR_TCP"),
            ("connection.start_tls", ssl.SSLError("private certificate"), "TLS"),
            ("http11.receive_response_headers", RuntimeError("private header"), "HTTP_HEADERS"),
            ("http11.receive_response_body", RuntimeError("private body"), "HTTP_BODY"),
        )
        for event, cause, phase in fixtures:
            seen = []

            async def fail(request):
                seen.append(request)
                await request.extensions["trace"](event + ".started", {"opaque": cause})
                raise httpx.ConnectError("private transport detail", request=request) from cause

            def client(**kw):
                self.assertIs(kw["trust_env"], False)
                self.assertIs(kw["follow_redirects"], False)
                self.assertIsNone(kw["proxy"])
                return original(transport=httpx.MockTransport(fail), **kw)

            with self.subTest(phase=phase), patch("simmer_master.rest_reads.httpx.AsyncClient", side_effect=client):
                from simmer_master.catalog import CatalogReads
                with self.assertRaises(ProviderError) as out:
                    CatalogReads(SimmerRestReads(catalog_enabled=True)).leaderboards()
                self.assertEqual((out.exception.code, out.exception.phase, out.exception.status),
                                 ("UPSTREAM_UNAVAILABLE", phase, None))
                self.assertEqual(str(out.exception), "Provider read is unavailable.")
                self.assertTrue(out.exception.__suppress_context__)
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0].method, "GET")
                self.assertNotIn("authorization", seen[0].headers)
