"""Archives written while SIM strategy grants existed stay readable and never usable again."""
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from simmer_master.storage.checkpoint import restore, snapshot
from simmer_master.storage.journal import DB, Journal, JournalDenied, journal_scope

INTENT = sha256(b"intent").hexdigest()
RECEIPT = sha256(b"receipt").hexdigest()
# The tables that version created on first use.
TABLES = """
CREATE TABLE sim_strategy_grants (
    grant_id TEXT PRIMARY KEY NOT NULL, scope TEXT NOT NULL, strategy TEXT NOT NULL, market TEXT NOT NULL,
    side TEXT NOT NULL, max_buy_sim TEXT, max_sell_shares TEXT,
    starts_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, revoked_at INTEGER);
CREATE TABLE sim_strategy_attempts (
    operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
    grant_id TEXT NOT NULL REFERENCES sim_strategy_grants(grant_id),
    action TEXT NOT NULL, quantity TEXT NOT NULL, claimed_at INTEGER);
CREATE TABLE sim_acknowledgements (
    operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
    scope TEXT NOT NULL, receipt_digest TEXT, conflicted INTEGER NOT NULL DEFAULT 0,
    UNIQUE(scope, receipt_digest));
"""


class RetiredProviderJournal(unittest.TestCase):
    def setUp(self):
        self.home = TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name, "journal")
        self.root.mkdir(mode=0o700)
        journal = Journal(self.root, "agent", create=True)
        self.waiting, self.done = (journal.prepare(f"retired-request-{i}", INTENT, venue="sim") for i in range(2))
        with sqlite3.connect(self.root / DB) as db:
            db.executescript(TABLES)
            db.execute("INSERT INTO sim_strategy_grants VALUES('grant_1',?,'s','m','yes','5',NULL,1,9,NULL)",
                       (journal_scope("agent"),))
            db.executemany("INSERT INTO sim_strategy_attempts VALUES(?,'grant_1','buy','1',?)",
                           [(self.waiting, None), (self.done, 5)])
            db.execute("INSERT INTO operation_events VALUES(?,1,'AMBIGUOUS',?)", (self.done, INTENT))
            db.execute("INSERT INTO sim_acknowledgements VALUES(?,?,?,0)", (self.done, journal_scope("agent"), RECEIPT))
        db.close()

    def rows(self, root):
        with sqlite3.connect(root / DB) as db:
            found = [db.execute("SELECT * FROM " + table).fetchall() for table in
                     ("operations", "operation_events", "sim_strategy_grants", "sim_strategy_attempts", "sim_acknowledgements")]
        db.close()
        return found

    def test_history_is_read_and_nothing_can_be_claimed(self):
        before = self.rows(self.root)
        journal = Journal(self.root, "agent")
        self.assertEqual(journal.operation_status(self.waiting)["status"], "PREPARED")
        self.assertEqual(journal.operation_status(self.done)["status"], "AMBIGUOUS")
        for attempt in (lambda: journal.claim_sim_attempt(self.waiting, INTENT),
                        lambda: journal.mark_ambiguous(self.waiting, INTENT),
                        lambda: journal.prepare("retired-request-0", INTENT, venue="sim")):
            with self.assertRaises(JournalDenied):
                attempt()
        self.assertFalse(journal.claim_sim_attempt(self.done, INTENT))
        self.assertEqual(self.rows(self.root), before)
        backup = Path(self.home.name, "backup")
        copy = Path(self.home.name, "copy")
        for path in (backup, copy):
            path.mkdir(mode=0o700)
        file, digest = snapshot(journal, backup)
        self.assertEqual(restore(file, digest, copy, "agent").operation_status(self.done)["status"], "AMBIGUOUS")
        self.assertEqual(self.rows(copy), before)
        # The same archive still serves new local operations.
        self.assertTrue(journal.claim_sim_attempt(journal.prepare("local-request-01", INTENT, venue="sim"), INTENT))

    def test_an_impossible_claim_still_makes_the_archive_unreadable(self):
        with sqlite3.connect(self.root / DB) as db:
            db.execute("UPDATE sim_strategy_attempts SET claimed_at=99 WHERE operation=?", (self.done,))
        db.close()
        with self.assertRaises(JournalDenied):
            Journal(self.root, "agent")
