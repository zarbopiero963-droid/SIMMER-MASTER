from contextlib import closing
import os
import subprocess
import sys
import concurrent.futures
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from simmer_master.strategy_drafts import (DraftError, DraftStore, make_legacy_wizard_validator,
                                           validate_r1_wizard)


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

    def test_drafts_of_the_removed_provider_can_only_be_read(self):
        old = dict(provider="simmer", environment="SIM")
        with patch("simmer_master.strategy_drafts.RETIRED", frozenset()):  # the version that knew it
            draft = self.open(**old).save("old", request="r1", expected_revision=0, payload={"a": 1})
        store = self.open(**old, validate_for_review=lambda payload: {})
        self.assertEqual(store.get("old"), draft)
        before = self.path.read_bytes()
        for write in (lambda: store.save("new", request="r2", expected_revision=0, payload={}),
                      lambda: store.save("old", request="r3", expected_revision=1, payload={}),
                      lambda: store.duplicate("old", "copy", source_revision=1, request="r4"),
                      lambda: store.archive("old", expected_revision=1, request="r5"),
                      lambda: store.prepare_delete("old", expected_revision=1),
                      lambda: store.prepare_review("old", expected_revision=1),
                      lambda: store.confirm_review("old", revision=1, review_id="x"),
                      lambda: self.open(provider="Simmer", environment="live").save(
                          "new", request="r6", expected_revision=0, payload={})):
            with self.assertRaisesRegex(DraftError, "Provider removed"):
                write()
        self.assertEqual(self.path.read_bytes(), before)
        self.path = self.path.with_name("absent.db")
        with self.assertRaisesRegex(DraftError, "Provider removed"):
            self.open(**old)
        self.assertFalse(self.path.exists())
        self.open().save("same-archive", request="r1", expected_revision=0, payload={})  # the others still write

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

    def test_scoped_live_listing_and_history_pages(self):
        for draft in ("a-1", "a-2", "b"):
            self.store.save(draft, request=draft, expected_revision=0, payload={})
        self.store.save("a-1", request="update", expected_revision=1, payload={})
        other = self.open(account="other")
        other.save("a-0", request="a-0", expected_revision=0, payload={})
        first = self.store.list_drafts(id_contains="a-", limit=1)
        self.assertEqual([(i["id"], i["revision"]) for i in first["items"]], [("a-1", 2)])
        second = self.store.list_drafts(id_contains="a-", limit=1, after=first["next_after"])
        self.assertEqual([i["id"] for i in second["items"]], ["a-2"])
        self.assertIsNone(second["next_after"])
        self.assertEqual(self.store.history("a-1", limit=1), {"revisions": [1], "next_after": 1})
        self.assertEqual(self.store.history("a-1", after=1), {"revisions": [2], "next_after": None})
        with self.assertRaisesRegex(DraftError, "Unknown draft"):
            other.history("a-1")
        with self.assertRaises(DraftError):
            self.store.list_drafts(limit=True)

    def test_restore_keeps_both_revisions_and_replays_original_receipt(self):
        original = {"flag": True, "empty": None}
        self.store.save("a", request="first", expected_revision=0, payload=original)
        self.store.save("a", request="second", expected_revision=1, payload=original)
        self.store.save("a", request="third", expected_revision=2, payload={"flag": 1})
        self.assertEqual(self.store.compare("a", left_revision=1, right_revision=3)["changed_keys"],
                         ["empty", "flag"])
        receipt = self.store.restore("a", request="undo", expected_revision=3, source_revision=1)
        self.assertEqual(receipt["revision"], 4)
        self.assertEqual(receipt["payload"], original)
        self.store.save("a", request="later", expected_revision=4, payload={})
        self.assertEqual(self.open().restore("a", request="undo", expected_revision=3, source_revision=1),
                         receipt)
        with self.assertRaisesRegex(DraftError, "Request payload conflict"):
            self.store.restore("a", request="undo", expected_revision=3, source_revision=2)
        with self.assertRaisesRegex(DraftError, "Request payload conflict"):
            self.store.save("a", request="undo", expected_revision=3, payload=original)
        with self.assertRaisesRegex(DraftError, "Draft revision conflict"):
            self.store.restore("a", request="stale", expected_revision=3, source_revision=1)
        self.assertEqual(self.store.get("a", revision=3)["payload"], {"flag": 1})
        self.assertFalse(receipt["executable"])

    def test_v1_migration_preserves_receipt(self):
        original = self.store.save("a", request="v1", expected_revision=0, payload={"saved": True})
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE b1_draft_confirmations")
            db.execute("DROP TABLE b1_draft_reviews")
            db.execute("DROP TABLE b1_delete_previews")
            db.execute("ALTER TABLE b1_draft_revisions DROP COLUMN state")
            db.execute("ALTER TABLE b1_draft_revisions DROP COLUMN recorded_at")
            db.execute("ALTER TABLE b1_draft_requests DROP COLUMN operation")
            db.execute("PRAGMA user_version=1")
        migrated = self.open()
        self.assertEqual(migrated.save("a", request="v1", expected_revision=0, payload={"saved": True}),
                         original)
        self.assertEqual(migrated.history("a")["revisions"], [1])

    def test_exact_review_persists_but_stale_unconfirmed_review_fails(self):
        def validate(payload):
            if "name" not in payload:
                raise DraftError("Incomplete strategy")
            return {"name": payload["name"]}

        self.store.save("a", request="zero", expected_revision=0, payload={})
        author = DraftStore(self.path, **self.scope, validate_for_review=validate)
        with self.assertRaisesRegex(DraftError, "Incomplete"):
            author.prepare_review("a", expected_revision=1)
        author.save("a", request="one", expected_revision=1, payload={"name": "first"})
        stale = author.prepare_review("a", expected_revision=2)
        author.save("a", request="two", expected_revision=2, payload={"name": "second"})
        with self.assertRaisesRegex(DraftError, "Draft revision conflict"):
            author.confirm_review("a", revision=2, review_id=stale["review_id"])
        review = author.prepare_review("a", expected_revision=3)
        self.assertEqual(review, author.prepare_review("a", expected_revision=3))
        other = self.open(account="other")
        other.save("a", request="new", expected_revision=0, payload={"name": "other"})
        with self.assertRaisesRegex(DraftError, "Unknown draft review"):
            other.confirm_review("a", revision=3, review_id=review["review_id"])
        saved = self.open().confirm_review("a", revision=3, review_id=review["review_id"])
        self.assertEqual(saved["state"], "SAVED")
        self.assertFalse(saved["executable"])
        self.assertEqual(saved["summary"], {"name": "second"})
        author.restore("a", request="restore", expected_revision=3, source_revision=2)
        self.assertEqual(self.open().get("a")["state"], "DRAFT")
        self.assertEqual(self.open().confirm_review("a", revision=3, review_id=review["review_id"]), saved)
        with self.assertRaisesRegex(DraftError, "Unknown draft review"):
            author.confirm_review("a", revision=4, review_id=stale["review_id"])

    def test_subprocess_exit_before_commit_and_after_commit_before_ack(self):
        child = """
import os, sys
from contextlib import contextmanager
from simmer_master.strategy_drafts import DraftStore

path, mode, owner, provider, environment, account = sys.argv[1:]
store = DraftStore(path, subject=owner, provider=provider,
                   environment=environment, account=account)
original = store._tx

@contextmanager
def interrupted(**kwargs):
    with original(**kwargs) as db:
        yield db
        if mode == "pre":
            os._exit(73)
    if mode == "post":
        os._exit(74)

store._tx = interrupted
store.save("crash", request="r", expected_revision=0, payload={"draft": True})
raise AssertionError("caller received a result")
"""
        for mode, code in (("pre", 73), ("post", 74)):
            result = subprocess.run(
                [sys.executable, "-c", child, str(self.path), mode,
                 *(self.scope[k] for k in ("subject", "provider", "environment", "account"))],
                capture_output=True, timeout=10,
            )
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(result.stdout, b"")
            if mode == "pre":
                with self.assertRaisesRegex(DraftError, "Unknown draft"):
                    self.open().get("crash")
                with closing(sqlite3.connect(self.path)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM b1_draft_requests").fetchone(), (0,))
        original = self.open().get("crash")
        self.open().save("crash", request="later", expected_revision=1, payload={})
        self.assertEqual(self.open().save(
            "crash", request="r", expected_revision=0, payload={"draft": True}
        ), original)
        self.assertEqual(self.open().history("crash")["revisions"], [1, 2])

    def test_sqlite_backup_restores_history_and_restore_receipt(self):
        self.store.save("a", request="first", expected_revision=0, payload={"step": 1})
        self.store.save("a", request="second", expected_revision=1, payload={"step": 2})
        receipt = self.store.restore("a", request="restore", expected_revision=2,
                                     source_revision=1)
        backup = self.path.with_name("backup.sqlite")
        fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(self.path)) as source, closing(sqlite3.connect(backup)) as target:
            source.backup(target)
            self.assertEqual(target.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
            self.assertEqual(target.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.store.save("a", request="later", expected_revision=3, payload={"step": 4})
        recovered = DraftStore(backup, **self.scope)
        self.assertEqual(recovered.history("a")["revisions"], [1, 2, 3])
        self.assertEqual(recovered.get("a", revision=2)["payload"], {"step": 2})
        self.assertEqual(recovered.restore("a", request="restore", expected_revision=2,
                                           source_revision=1), receipt)
        with self.assertRaisesRegex(DraftError, "Request payload conflict"):
            recovered.restore("a", request="restore", expected_revision=3, source_revision=2)
        self.assertEqual(recovered.get("a"), receipt)
        self.assertEqual(self.store.get("a")["revision"], 4)

    def test_edit_while_review_is_rendering_rejects_stale_review(self):
        def validate(payload):
            self.store.save("a", request="concurrent", expected_revision=1, payload={"new": True})
            return payload

        self.store.save("a", request="old", expected_revision=0, payload={"old": True})
        author = DraftStore(self.path, **self.scope, validate_for_review=validate)
        with self.assertRaisesRegex(DraftError, "Draft revision conflict"):
            author.prepare_review("a", expected_revision=1)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM b1_draft_reviews").fetchone(), (0,))

    def test_wizard_round_trips_incomplete_then_confirms_legacy_spec(self):
        partial = {"schema_version": 1, "name": "sample", "spec": None,
                   "wizard": {"step": "market", "selections": {"league": None, "live": False, "market": "another-fixture", "stake_units": 2},
                              "decisions": [], "pending": ["market"]}}
        validator = make_legacy_wizard_validator(capabilities=["entry"])
        wizard = DraftStore(self.path, **self.scope, validate_for_review=validator)
        wizard.save("a", request="begin", expected_revision=0, payload=partial)
        self.assertEqual(self.open().get("a")["payload"], partial)
        with self.assertRaisesRegex(DraftError, "pending"):
            wizard.prepare_review("a", expected_revision=1)
        spec = dict(sport="football", competition="fixture", market="fixture",
                    entry=[dict(field="price_bps", op="lte", value=4000)],
                    exit=[dict(field="elapsed_seconds", op="gte", value=3600)],
                    actions=[dict(kind="entry", fraction_bps=10000)],
                    budget_units=1000, stake_units=10, max_positions=3, interval_seconds=60)
        complete = dict(partial, spec=spec, wizard=dict(partial["wizard"], pending=[]))
        wizard.save("a", request="spec", expected_revision=1, payload=complete)
        result = wizard.prepare_review("a", expected_revision=2)
        self.assertEqual(result["summary"]["configuration"], spec)
        self.assertNotIn("wizard", result["summary"])
        self.assertNotIn("another-fixture", repr(result["summary"]))
        self.assertIs(wizard.get("a")["payload"]["wizard"]["selections"]["live"], False)
        saved = self.open().confirm_review("a", revision=2, review_id=result["review_id"])
        self.assertEqual(saved["summary"], result["summary"])
        self.assertFalse(saved["executable"])
        for bad in (
            dict(complete, capabilities=["exit"]),
            dict(complete, spec=dict(spec, actions=[dict(kind="exit", fraction_bps=10000)])),
            dict(complete, spec={"condition": {"op": "AND", "args": []}}),
        ):
            with self.assertRaises(DraftError):
                validator(bad)

    def test_concurrent_exact_confirmation_has_one_receipt(self):
        owner = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        owner.save("a", request="new", expected_revision=0, payload={"name": "strategia"})
        review = owner.prepare_review("a", expected_revision=1)["review_id"]
        barrier = threading.Barrier(2)
        def confirm(_):
            barrier.wait(timeout=3)
            return self.open().confirm_review("a", revision=1, review_id=review)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            a, b = list(pool.map(confirm, range(2)))
        self.assertEqual(a, b)
        self.assertFalse(a["executable"])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM b1_draft_confirmations").fetchone(), (1,))

    def test_scoped_duplicate_copies_only_exact_snapshot_and_replays_receipt(self):
        owner = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        owner.save("source", request="one", expected_revision=0, payload={"name": "a"})
        owner.save("source", request="two", expected_revision=1, payload={"name": "a"})
        latest = owner.prepare_review("source", expected_revision=2)
        owner.confirm_review("source", revision=2, review_id=latest["review_id"])
        copy = owner.duplicate("source", "copy", source_revision=1, request="dup")
        self.assertEqual(copy, {"id": "copy", "revision": 1, "state": "DRAFT",
                                "executable": False, "payload": {"name": "a"}})
        with self.assertRaisesRegex(DraftError, "Unknown draft review"):
            owner.confirm_review("copy", revision=1, review_id=latest["review_id"])
        with self.assertRaisesRegex(DraftError, "Request payload conflict"):
            owner.duplicate("source", "copy", source_revision=2, request="dup")
        with self.assertRaisesRegex(DraftError, "Unknown source"):
            self.open(account="other").duplicate("source", "copy", source_revision=1, request="dup")
        self.assertEqual(self.open().duplicate("source", "copy", source_revision=1, request="dup"), copy)
        self.assertRegex(self.open().metadata("copy")["recorded_at"], r"T\d{2}:\d{2}:\d{2}\.\d{3}Z$")

    def test_archive_invalidates_review_and_removal_requires_exact_confirmation(self):
        owner = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        owner.save("a", request="new", expected_revision=0, payload={"name": "retained"})
        review = owner.prepare_review("a", expected_revision=1)
        stale = owner.prepare_delete("a", expected_revision=1)
        archived = owner.archive("a", expected_revision=1, request="archive")
        self.assertEqual(archived["state"], "ARCHIVED")
        self.assertEqual(owner.get("a"), archived)
        with self.assertRaisesRegex(DraftError, "Draft revision conflict"):
            owner.confirm_review("a", revision=1, review_id=review["review_id"])
        with self.assertRaisesRegex(DraftError, "Draft is not editable"):
            owner.prepare_review("a", expected_revision=2)
        with self.assertRaisesRegex(DraftError, "Draft is not editable"):
            owner.save("a", request="edit", expected_revision=2, payload={})
        for token in (stale["confirmation"], review["review_id"], "unknown"):
            with self.assertRaisesRegex(DraftError, "Unknown deletion confirmation"):
                owner.delete("a", expected_revision=2, request="delete", confirmation=token)
        token = owner.prepare_delete("a", expected_revision=2)["confirmation"]
        wrong_scope = self.open(account="other")
        wrong_scope.save("a", request="new", expected_revision=0, payload={})
        wrong_scope.archive("a", expected_revision=1, request="archive")
        with self.assertRaisesRegex(DraftError, "Unknown deletion confirmation"):
            wrong_scope.delete("a", expected_revision=2, request="delete", confirmation=token)
        removed = owner.delete("a", expected_revision=2, request="delete", confirmation=token)
        self.assertEqual(removed, self.open().delete("a", expected_revision=2, request="delete",
                                                      confirmation=token))
        self.assertEqual(removed["state"], "REMOVED")
        self.assertEqual(removed["payload"], {})
        self.assertEqual(owner.list_drafts()["items"], [])
        with self.assertRaisesRegex(DraftError, "Unknown draft"):
            owner.get("a")
        self.assertEqual(owner.get("a", revision=1)["payload"], {"name": "retained"})
        with self.assertRaisesRegex(DraftError, "Draft is not editable"):
            owner.restore("a", expected_revision=3, source_revision=1, request="undo")
        with self.assertRaisesRegex(DraftError, "Unknown source"):
            owner.duplicate("a", "new", request="copy", source_revision=1)
        self.assertEqual(owner.archive("a", expected_revision=1, request="archive"), archived)

    def test_v3_migration_preserves_review_receipt_and_does_not_invent_date(self):
        owner = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        original = owner.save("legacy", request="legacy", expected_revision=0, payload={"v": 3})
        review = owner.prepare_review("legacy", expected_revision=1)["review_id"]
        saved = owner.confirm_review("legacy", revision=1, review_id=review)
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE b1_delete_previews")
            db.execute("ALTER TABLE b1_draft_revisions DROP COLUMN state")
            db.execute("ALTER TABLE b1_draft_revisions DROP COLUMN recorded_at")
            db.execute("PRAGMA user_version=3")
        recovered = self.open()
        self.assertIsNone(recovered.metadata("legacy")["recorded_at"])
        self.assertEqual(recovered.save("legacy", request="legacy", expected_revision=0,
                                        payload={"v": 3}), original)
        self.assertEqual(recovered.confirm_review("legacy", revision=1, review_id=review), saved)
        recovered.archive("legacy", expected_revision=1, request="archive")
        self.assertIsNotNone(recovered.metadata("legacy")["recorded_at"])

    def test_native_r1_deep_recipe_round_trip_and_exact_confirmation(self):
        leaf = {"op": "BETWEEN", "field": "ask_micros", "value": ["10.00", "90.25"]}
        nested = {"op": "OR", "children": [leaf, {"op": "FOR", "condition": leaf,
                                                "duration_s": 2, "max_gap_s": 1}]}
        for _ in range(9):
            nested = {"op": "NOT", "children": [nested]}
        spec = {"version": 1, "market": "demo-1", "branches": [{
            "id": "test", "condition": {"version": 1, "condition": nested},
            "action": "buy", "quantity": 1, "expires_after_s": 2,
        }]}
        wizard = {"step": "review", "pending": [],
                  "selections": {"market": "another", "quantity": 200},
                  "decisions": [{"message": "old selection"}]}
        payload = {"schema_version": 1, "configuration_kind": "R1_REPLAY_V1",
                   "name": "nested offline", "spec": spec, "wizard": wizard}
        owner = DraftStore(self.path, **self.scope, validate_for_review=validate_r1_wizard)
        owner.save("r1", request="r1-new", expected_revision=0, payload=payload)
        reopened = DraftStore(self.path, **self.scope, validate_for_review=validate_r1_wizard)
        self.assertEqual(reopened.get("r1")["payload"], payload)
        review = reopened.prepare_review("r1", expected_revision=1)
        self.assertEqual(review["summary"]["configuration"], spec)
        self.assertNotIn("wizard", review["summary"])
        self.assertNotIn("another", repr(review["summary"]))
        saved = self.open().confirm_review("r1", revision=1, review_id=review["review_id"])
        self.assertFalse(saved["executable"])
        self.assertEqual(saved, self.open().confirm_review("r1", revision=1, review_id=review["review_id"]))
        for bad_branch in (
            dict(spec["branches"][0], action="withdraw"),
            dict(spec["branches"][0], condition={"version": 1, "condition":
                                                 {"op": "LT", "field": "balance", "value": "3"}}),
        ):
            with self.assertRaisesRegex(DraftError, "not supported"):
                validate_r1_wizard(dict(payload, spec=dict(spec, branches=[bad_branch])))
        too_deep = {}
        for _ in range(33):
            too_deep = {"next": too_deep}
        with self.assertRaisesRegex(DraftError, "too complex"):
            owner.save("deep", request="deep", expected_revision=0, payload=too_deep)

    def test_pending_v4_review_requires_new_summary(self):
        owner = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        owner.save("a", request="a", expected_revision=0, payload={"name": "one"})
        old = owner.prepare_review("a", expected_revision=1)["review_id"]
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA user_version=4")
        reopened = DraftStore(self.path, **self.scope, validate_for_review=lambda value: value)
        with self.assertRaisesRegex(DraftError, "Unknown draft review"):
            reopened.confirm_review("a", revision=1, review_id=old)
        fresh = reopened.prepare_review("a", expected_revision=1)["review_id"]
        self.assertNotEqual(old, fresh)
        self.assertEqual(reopened.confirm_review("a", revision=1, review_id=fresh)["state"], "SAVED")
