import concurrent.futures
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from simmer_master.strategy_drafts import DraftError, DraftStore


class PersistentDraftTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "drafts.db"
        self.scope = dict(subject="owner-1", provider="sx", environment="toronto",
                          account="account-1")
        self.store = self.open()

    def open(self, **overrides):
        return DraftStore(self.path, **(self.scope | overrides))

    def test_incomplete_reopen_and_lost_ack_return_original_snapshot(self):
        created = self.store.save("a", request="new", expected_revision=0, payload={})
        self.assertEqual(created, {"id": "a", "revision": 1, "state": "DRAFT",
                                   "executable": False, "payload": {}})
        self.open().save("a", request="edit", expected_revision=1,
                         payload={"notes": "unfinished"})
        self.assertEqual(self.open().save("a", request="new", expected_revision=0, payload={}),
                         created)
        self.assertEqual(self.open().get("a", revision=1), created)
        self.assertEqual(self.open().get("a")["revision"], 2)

    def test_conflicts_do_not_mutate_history(self):
        self.store.save("a", request="new", expected_revision=0, payload={"a": 1, "b": 2})
        replay = self.store.save("a", request="new", expected_revision=0, payload={"b": 2, "a": 1})
        self.assertEqual(replay, self.store.get("a"))
        for draft, request, rev, value in [("a", "new", 0, {}), ("b", "new", 0, {"a": 1, "b": 2}),
                                            ("a", "new", 1, {"a": 1, "b": 2}), ("a", "other", 0, {})]:
            with self.assertRaises(DraftError):
                self.store.save(draft, request=request, expected_revision=rev, payload=value)
        self.assertEqual(self.store.get("a"), replay)
        with self.assertRaises(DraftError):
            self.store.get("a", revision=2)

    def test_each_scope_dimension_isolated(self):
        self.store.save("a", request="same", expected_revision=0, payload={"original": 1})
        for key in self.scope:
            with self.subTest(dimension=key):
                other = self.open(**{key: "different"})
                with self.assertRaisesRegex(DraftError, "Unknown draft"):
                    other.get("a")
                other.save("a", request="same", expected_revision=0, payload={"other": key})
                self.assertEqual(other.get("a")["payload"], {"other": key})
        self.assertEqual(self.store.get("a")["payload"], {"original": 1})

    def test_cas_and_idempotent_concurrency(self):
        self.store.save("a", request="new", expected_revision=0, payload={})

        def run_pair(ids, revision):
            barrier = threading.Barrier(2)

            def worker(request):
                barrier.wait(timeout=3)
                try:
                    return self.store.save("a", request=request, expected_revision=revision, payload={})
                except DraftError as error:
                    return str(error)

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                return list(pool.map(worker, ids))

        results = run_pair(("x", "y"), 1)
        self.assertEqual(sum(isinstance(item, dict) for item in results), 1)
        self.assertIn("Draft revision conflict", results)
        both = run_pair(("same", "same"), 2)
        self.assertEqual(both, [self.store.get("a"), self.store.get("a")])
        self.assertEqual(both[0]["revision"], 3)

    def test_invalid_inputs_never_allocate_revision(self):
        cyclic = {}
        cyclic["x"] = cyclic
        for value in (cyclic, {"x": 1.0}, {"x": object()}, {"x": ["X" * 8192] * 10}):
            with self.assertRaises(DraftError):
                self.store.save("a", request="new", expected_revision=0, payload=value)
        self.assertEqual(self.store.save("a", request="new", expected_revision=0,
                                         payload={})["revision"], 1)

    def test_failed_receipt_insertion_rolls_back_revision(self):
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TRIGGER stop_b1_requests BEFORE INSERT ON b1_draft_requests
                BEGIN SELECT RAISE(ABORT, 'fixture failure'); END""")
        with self.assertRaisesRegex(DraftError, "Draft storage unavailable"):
            self.store.save("a", request="new", expected_revision=0, payload={})
        with self.assertRaisesRegex(DraftError, "Unknown draft"):
            self.store.get("a")
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TRIGGER stop_b1_requests")
        self.assertEqual(self.store.save("a", request="new", expected_revision=0,
                                         payload={})["revision"], 1)

    def test_refuses_foreign_database_and_nonprivate_files(self):
        outside = self.path.with_name("existing.sqlite")
        with sqlite3.connect(outside) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER)")
        outside.chmod(0o600)
        before = outside.read_bytes()
        with self.assertRaisesRegex(DraftError, "Not a draft database"):
            DraftStore(outside, **self.scope)
        self.assertEqual(outside.read_bytes(), before)
        self.path.chmod(0o644)
        with self.assertRaisesRegex(DraftError, "private regular file"):
            self.open()
