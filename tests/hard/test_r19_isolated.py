"""Deterministic local HARD cases. No provider calls, even for injected failures."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import errno
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import tempfile
from time import perf_counter
import tracemalloc
import unittest
from unittest.mock import patch

import anyio
import httpx

from simmer_master.execution.sim_order import AmbiguousOrder, Order, SimOrders, SimPost
from simmer_master.ops.replay_worker import DB, Job, ReplayWorker
from simmer_master.rest_reads import (
    HttpResponse, ProviderError, SimmerRestReads, _json_object, _read_with_deadline,
)
from simmer_master.storage.journal import Journal

FUZZ_SEED = 0x1900A
FUZZ_COUNT = 2048
HEX = "ab" * 32
PLAN, BUILD = "a" * 64, "b" * 64
JOBS = {"fixture": Job(60, "pr17-synthetic-v2")}


class IsolatedHard(unittest.TestCase):
    def test_seeded_json_grammar(self):
        rng = random.Random(FUZZ_SEED)
        seen = set()
        digest = hashlib.sha256()
        for i in range(FUZZ_COUNT):
            whole, fraction = rng.randrange(1, 100000), rng.randrange(100000000)
            field = f"{whole}.{fraction:08d}"
            base = f'{{"case":{i},"value":{field},"meta":{{"sequence":{i}}}}}'.encode("ascii")
            family = i % 8
            candidate = (
                base, base[:-1], base.replace(b'"value":', b'"value":NaN,"other":', 1),
                base.replace(b'"sequence":', b'"sequence":0,"sequence":', 1),
                b"[" + base + b"]", base + b"x",
                base.replace(b'"meta"', b'"\xff"', 1), base,
            )[family]
            media = "text/plain" if family == 7 else "application/json; charset=utf-8"
            pair = (candidate, media)
            self.assertNotIn(pair, seen)
            seen.add(pair)
            digest.update(hashlib.sha256(candidate).digest() + bytes((family,)))
            response = HttpResponse(200, {"Content-Type": media}, candidate)
            with self.subTest(case=i, family=family, sha256=hashlib.sha256(candidate).hexdigest()):
                if family == 0:
                    obj = _json_object(response)
                    # Construct the expected number from independent integer units.
                    self.assertEqual(obj, {"case": i, "value": Decimal(whole * 100000000 + fraction)
                                           / Decimal(100000000), "meta": {"sequence": i}})
                else:
                    with self.assertRaises(ProviderError) as err:
                        _json_object(response)
                    self.assertEqual(err.exception.code, "SCHEMA_MISMATCH")
        self.assertEqual(len(seen), FUZZ_COUNT)
        print(json.dumps({"fuzz_seed": FUZZ_SEED, "distinct": len(seen),
                          "family_counts": [FUZZ_COUNT // 8] * 8, "input_sha256": digest.hexdigest(),
                          "scope": "bounded synthetic JSON/media grammar"}, sort_keys=True))

    def test_transport_timeout_phase_dns_tls_and_total_deadline(self):
        original = httpx.AsyncClient
        fixtures = (
            (httpx.ConnectTimeout, TimeoutError, "connect"),
            (httpx.ReadTimeout, TimeoutError, "read"),
            (httpx.WriteTimeout, TimeoutError, "write"),
            (httpx.PoolTimeout, TimeoutError, "pool"),
            (httpx.ConnectError, OSError, "dns resolution failed"),
            (httpx.ConnectError, OSError, "tls certificate rejected"),
            (None, TimeoutError, "total timeout"),
        )
        for fault, expected, label in fixtures:
            seen = []
            async def handler(request):
                seen.append(request)
                if fault is None:
                    await anyio.sleep_forever()
                raise fault(label, request=request)
            def client(**kw):
                self.assertIs(kw["trust_env"], False)
                self.assertIs(kw["follow_redirects"], False)
                return original(transport=httpx.MockTransport(handler), **kw)
            with self.subTest(phase=label), patch("simmer_master.rest_reads.httpx.AsyncClient", side_effect=client):
                async def run():
                    return await _read_with_deadline("GET", "https://offline.invalid/fixture", {}, .1, None, False)
                with self.assertRaises(expected):
                    anyio.run(run)
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0].method, "GET")
                self.assertNotIn("Authorization", seen[0].headers)

    def test_http_status_retry_after_without_retry(self):
        for status in (408, 429, 500, 502, 503, 504):
            seen = []
            def transfer(method, url, headers, timeout):
                seen.append((method, url, headers))
                return HttpResponse(status, {"retry-after":"19"}, b"not echoed")
            with self.subTest(status=status), self.assertRaises(ProviderError) as error:
                SimmerRestReads(transport=transfer).health()
            self.assertEqual(len(seen), 1)
            self.assertEqual(seen[0][:2], ("GET", "https://api.simmer.markets/api/sdk/health"))
            self.assertNotIn("Authorization", seen[0][2])
            self.assertEqual(error.exception.status, status)
            self.assertEqual(error.exception.code, "RATE_LIMITED" if status == 429 else "UPSTREAM_UNAVAILABLE")
            self.assertEqual(error.exception.retry_after_ms, 19000 if status == 429 else None)

    def test_mock_write_timeout_or_unavailability_retains_ambiguous_intent(self):
        order = {"market_id":"fixture-match","action":"buy","side":"yes","venue":"sim",
                 "dry_run":False,"idempotency_key":"r19-ambiguous-0000","amount":"2.00"}
        replies = (httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,
                   httpx.ConnectError, 429, 500, 502, 503, 504)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            journal = Journal(root, "r19-timeout-fixture", create=True)
            for i, reply in enumerate(replies):
                args = {**order, "idempotency_key":f"r19-ambiguous-{i:04d}"}
                wire = []
                def handler(req):
                    wire.append((req.method, req.url.path))
                    if isinstance(reply, int):
                        return httpx.Response(reply, json={})
                    raise reply("synthetic transport fault", request=req)
                with self.subTest(fault=str(reply)):
                    for _ in range(2):
                        service = SimOrders(journal=journal, pin="offline-agent", api_key="fixture-only",
                                            identity=lambda: {"agent_id":"offline-agent",
                                                              "real_trading_enabled":False},
                                            permit=Order.parse(args),
                                            post=SimPost(transport=httpx.MockTransport(handler)))
                        with self.assertRaises(AmbiguousOrder) as err:
                            service.call(**args)
                        journal = Journal(root, "r19-timeout-fixture")
                        self.assertEqual(journal.operation_status(err.exception.operation_id)["status"],
                                         "AMBIGUOUS")
                    self.assertEqual(wire, [("POST", "/api/sdk/trade")])

    def test_replay_durable_state_after_locked_db_and_injected_enospc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = ReplayWorker(root, create=True)
            worker.resume(PLAN, BUILD)
            self.assertEqual(worker.step(PLAN, JOBS, BUILD, 180), "progress")
            locker = sqlite3.connect(root / DB)
            try:
                locker.execute("BEGIN IMMEDIATE")
                with self.assertRaisesRegex(sqlite3.OperationalError, "locked"):
                    worker.step(PLAN, JOBS, BUILD, 240)
            finally:
                locker.close()
            with patch("simmer_master.ops.replay_worker.replay",
                       side_effect=OSError(errno.ENOSPC, "injected synthetic storage failure")):
                with self.assertRaises(OSError) as exc:
                    worker.step(PLAN, JOBS, BUILD, 240)
                self.assertEqual(exc.exception.errno, errno.ENOSPC)
            worker = ReplayWorker(root, recover=True)
            self.assertEqual(worker.status()["total"], 1)
            self.assertEqual(worker.status()["last_slot"], 180)
            self.assertEqual(worker.step(PLAN, JOBS, BUILD, 240), "progress")
            self.assertEqual(worker.step(PLAN, JOBS, BUILD, 240), "idle")
            self.assertEqual(worker.status()["total"], 2)

    def test_bounded_journal_load_keeps_exactly_one_claim_per_key(self):
        requests, distinct, workers = 256, 16, 8
        with tempfile.TemporaryDirectory() as tmp:
            journal = Journal(Path(tmp), "r19-offline-stress", create=True)
            def claim(i):
                tick = perf_counter()
                op = journal.prepare(f"r19-local-key-{i % distinct:02}", HEX, venue="sim")
                won = journal.claim_sim_attempt(op, HEX)
                return op, won, perf_counter() - tick

            start = perf_counter()
            tracemalloc.start()
            try:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results = list(pool.map(claim, range(requests)))
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            elapsed = perf_counter() - start
            unique = {op for op, _, _ in results}
            winners = [op for op, won, _ in results if won]
            self.assertEqual(len(unique), distinct)
            self.assertEqual(len(winners), distinct)
            self.assertEqual(set(winners), unique)
            reopened = Journal(Path(tmp), "r19-offline-stress")
            self.assertTrue(all(reopened.operation_status(op)["status"] == "AMBIGUOUS" for op in unique))
            self.assertLess(elapsed, 20)
            self.assertLess(peak, 32 * 1024 * 1024)
            durations = sorted(latency for _, _, latency in results)
            print(json.dumps({"scope": "local sqlite claims only", "requests": requests,
                              "jobs": distinct, "workers": workers, "claims": len(winners),
                              "duplicate_claims": len(winners) - len(set(winners)),
                              "duration_ms": round(elapsed * 1000, 3), "peak_python_bytes": peak,
                              "p50_ms": round(1000 * durations[127], 3),
                              "p95_ms": round(1000 * durations[243], 3),
                              "p99_ms": round(1000 * durations[253], 3)}, sort_keys=True))
