"""Offline regression fixtures for the proposed catalog matrix; no provider I/O."""
import hashlib
import json
import re
import tempfile
import unittest
from pathlib import Path

from contracts.catalog.build_pr04_matrix import PIN, build, pointer, render

ROOT = Path(__file__).resolve().parents[1]


class CatalogMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheet = build(ROOT)
        cls.reads = {row["path"]: row for row in cls.sheet["catalog_reads_documentary"]}
        cls.writes = {row["path"]: row for row in cls.sheet["mutations_disabled"]}

    def params(self, path):
        return {p["name"]: p for p in self.reads[path]["parameters"]}

    def test_pinned_input_and_deterministic_artifact(self):
        path = ROOT/"docs_acquired/openapi.md"
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), PIN)
        self.assertEqual(render(ROOT), (ROOT/"contracts/catalog/pr04_catalog_matrix.json").read_text())

    def test_wrong_document_hash_does_not_generate(self):
        with tempfile.TemporaryDirectory() as tr:
            folder = Path(tr)/"docs_acquired"
            folder.mkdir()
            (folder/"openapi.md").write_text("{}")
            with self.assertRaisesRegex(ValueError,"pinned OpenAPI digest"):
                build(Path(tr))

    def test_read_route_inventory_matches_pr04_openapi_rows(self):
        spec = (ROOT/"roadmap/pr_specs/PR04.md").read_text()
        expected = set(re.findall(r"^\| `REST-GET([^\x60]+)`",spec,re.M))
        self.assertEqual(expected, set(self.reads))
        self.assertEqual(len(expected),12)
        for route,row in self.reads.items():
            self.assertEqual(row["method"],"GET")
            self.assertTrue(row["source"].endswith(pointer("GET",route)))

    def test_mutation_paths_isolated_including_source_only_event(self):
        names = {"/api/sdk/markets/import", "/api/sdk/markets/import/kalshi",
                 "/api/sdk/markets/import/kalshi/event"}
        self.assertEqual(set(self.writes),names)
        self.assertFalse(names & set(self.reads))
        self.assertTrue(all(x["method"]=="POST" and x["gate"]=="REVIEW_NOT_EXECUTABLE"
                            for x in self.writes.values()))
        row = self.writes["/api/sdk/markets/import/kalshi/event"]
        self.assertEqual(row["source_type"],"SDK_SOURCE_ONLY")
        self.assertIsNone(row["overview_import_family_rpm"])

    def test_http_parameter_shapes_and_auth_separation(self):
        cat = self.params("/api/sdk/markets")
        self.assertEqual(cat["limit"]["schema"]["default"],50)
        self.assertEqual(cat["offset"]["schema"]["default"],0)
        self.assertEqual(cat["venue"]["in"],"query")
        history = self.params("/api/sdk/markets/{market_id}/history")
        self.assertTrue(history["market_id"]["required"])
        self.assertEqual(history["market_id"]["in"],"path")
        self.assertEqual(history["interval"]["schema"]["default"],15)
        quote = self.params("/api/sdk/markets/{market_id}/executable-price")
        self.assertTrue({"side","action"}.issubset({k for k,v in quote.items() if v["required"]}))
        self.assertEqual(self.reads["/api/sdk/markets/{market_id}/executable-price"]["gate"],
                         "CONDITIONAL_PUBLIC_DATA_ONLY")
        self.assertNotIn("/api/markets",self.reads)
        self.assertEqual(self.sheet["non_rest_source_only"][0]["tool"],"simmer_browse_markets")

    def test_quota_and_entitlements_are_not_conflated(self):
        for path,limits in {
            "/api/sdk/markets":[60,180,600],
            "/api/sdk/markets/importable":[6,18,60],
            "/api/sdk/context/{market_id}":[20,60,200],
        }.items():
            self.assertEqual(list(self.reads[path]["rates_rpm_documented"].values()),limits)
        self.assertIsNone(self.reads["/api/leaderboard/all"]["rates_rpm_documented"])
        self.assertTrue(all(r["effective_entitlement"]=="NOT_RUN" for r in self.reads.values()))
        self.assertEqual(self.sheet["status"],"OFFLINE_DOCUMENTED_ONLY")

    def test_context_blocks_cross_venue_even_with_sim_filter(self):
        route = "/api/sdk/context/{market_id}"
        venue = self.params(route)["venue"]["schema"]
        self.assertEqual(venue["default"],"all")
        self.assertIn("Response always includes per-venue",venue["description"])
        self.assertEqual(self.reads[route]["gate"],"BLOCKED_CROSS_VENUE_PRIVATE_DATA")

    def test_snapshot_sane_json(self):
        data = (ROOT/"contracts/catalog/pr04_catalog_matrix.json").read_text()
        self.assertCountEqual(json.loads(data),self.sheet)
        self.assertNotIn("api_key",data)
        self.assertNotIn("Authorization:",data)


if __name__ == "__main__":
    unittest.main()
