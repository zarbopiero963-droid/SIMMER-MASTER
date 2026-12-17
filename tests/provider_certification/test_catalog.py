from pathlib import Path
import unittest

from provider_certification.catalog import BY_ID, CATALOG, GROUPS, MODES
from provider_certification.safety import MAX_BUYS_PER_RUN

REPO = Path(__file__).resolve().parents[2]


class CatalogTests(unittest.TestCase):
    def test_all_twelve_groups_are_covered(self):
        self.assertEqual(set(GROUPS), set(range(1, 13)))
        for group in GROUPS:
            with self.subTest(group=group):
                self.assertTrue([c for c in CATALOG if c.group == group])

    def test_ids_unique_and_modes_closed(self):
        self.assertEqual(len(BY_ID), len(CATALOG))
        for case in CATALOG:
            with self.subTest(case=case.id):
                self.assertIn(case.mode, MODES)
                self.assertNotIn("LIVE", case.mode)
                prefix = {"READ_ONLY": "RO-", "SIM_WRITE": "SW-"}.get(case.mode)
                if prefix:
                    self.assertTrue(case.id.startswith(prefix))
                if case.mode == "NOT_VERIFIABLE":
                    self.assertTrue(case.reason, "a NOT_VERIFIABLE case must say why")
                if case.mode == "OFFLINE":
                    self.assertTrue(case.refs)
                if case.mode != "SIM_WRITE":
                    self.assertEqual(case.buys, 0)
                if case.derived_from:
                    self.assertIn(case.derived_from, BY_ID)

    def test_offline_references_exist_unless_pending_pr(self):
        for case in CATALOG:
            for ref in case.refs:
                with self.subTest(case=case.id, ref=ref):
                    if case.depends_on:
                        continue  # evidence lives in the pending PR named by depends_on
                    self.assertTrue((REPO / ref).is_file(), ref)

    def test_write_cases_need_the_live_hard_block_and_stay_within_budget(self):
        writes = [c for c in CATALOG if c.mode == "SIM_WRITE"]
        self.assertTrue(writes)
        for case in writes:
            self.assertEqual(case.depends_on, "PR #99", case.id)
        self.assertLessEqual(sum(c.buys for c in writes), MAX_BUYS_PER_RUN)

    def test_live_attempt_is_explicitly_excluded(self):
        self.assertEqual(BY_ID["C04-NV-01"].mode, "NOT_VERIFIABLE")
        self.assertIn("Forbidden", BY_ID["C04-NV-01"].reason)



class DocumentationTests(unittest.TestCase):
    def test_document_lists_every_case_and_the_total(self):
        text = (REPO / "docs" / "PROVIDER_CERTIFICATION.md").read_text()
        for case in CATALOG:
            self.assertIn("| " + case.id + " | " + case.mode + " |", text)
        self.assertIn("Totale casi: %d" % len(CATALOG), text)

    def test_example_authorization_is_unusable_as_is(self):
        from provider_certification.safety import CertificationRefused, SimWriteAuthorization
        raw = (REPO / "docs" / "provider-certification" / "sim-write-authorization.example.json").read_bytes()
        with self.assertRaises(CertificationRefused):
            SimWriteAuthorization.parse(raw)


if __name__ == "__main__":
    unittest.main()
