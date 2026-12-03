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
