"""Private state separation through the actual MCP STDIO entrypoint, no provider."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master import mcp_stdio
from simmer_master.storage.journal import Journal, JournalDenied
from simmer_master.storage.profile import open_profile_journal, select_namespace


BASE = Path(__file__).resolve().parents[1]
OP_KEY, INTENT = "fixture-profile-key", "2" * 64


class ProfileStorageTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        self.root = Path(self.home.name)

    def prepare_state(self, agent):
        ns = select_namespace(mode="SIM", venue="sim", agent=agent)
        parent = self.root / ("profile-v1-" + ns.identifier)
        parent.mkdir(mode=0o700)
        for name in ("journal", "evidence"):
            (parent / name).mkdir(mode=0o700)
        j = Journal(parent / "journal", agent, create=True)
        return ns, parent / "evidence", j

    def test_namespace_matrix_is_exact_and_denies_live_before_storage(self):
        triples = [("SIM","sim","fixture-a"), ("SIM","sim","fixture-b"),
                   ("LIVE","polymarket","fixture-a"), ("LIVE","kalshi","fixture-a")]
        ids = {select_namespace(mode=m, venue=v, agent=a).identifier for m,v,a in triples}
        self.assertEqual(len(ids), 4)
        for mode, venue, agent in ((None,"sim","fixture-a"), ("SIM","SIM","fixture-a"),
            ("LIVE","sim","fixture-a"), ("SIM","kalshi","fixture-a"), ("SIM","sim","../fixture")):
            with self.subTest(mode=mode, venue=venue, agent=agent), self.assertRaises(ValueError):
                select_namespace(mode=mode, venue=venue, agent=agent)
        for venue in ("polymarket", "kalshi"):
            live = select_namespace(mode="LIVE", venue=venue, agent="fixture-a")
            with self.assertRaisesRegex(JournalDenied, "LIVE has no storage"):
                open_profile_journal(self.root / "not-present", live, evidence=self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_copied_foreign_journal_and_evidence_are_refused(self):
        _, evidence_a, ja = self.prepare_state("fixture-a")
        b, eb, jb = self.prepare_state("fixture-b")
        ja.prepare(OP_KEY, INTENT, venue="sim")
        with self.assertRaisesRegex(JournalDenied, "Evidence directory"):
            open_profile_journal(self.root, b, evidence=evidence_a)
        shutil.copyfile(ja.path, jb.path)
        with self.assertRaisesRegex(JournalDenied, "another agent"):
            open_profile_journal(self.root, b, evidence=eb)

    def test_aliased_evidence_is_refused(self):
        a, ea, _ = self.prepare_state("fixture-a")
        _, eb, _ = self.prepare_state("fixture-b")
        ea.rmdir()
        ea.symlink_to(eb, target_is_directory=True)
        with self.assertRaises(JournalDenied):
            open_profile_journal(self.root, a, evidence=ea)
