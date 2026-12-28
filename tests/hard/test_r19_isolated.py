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

from simmer_master.ops.replay_worker import DB, Job, ReplayWorker
from simmer_master.provider_http import HttpResponse, ProviderError, _json_object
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
