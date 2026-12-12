"""Offline owner-private SQLite history tests, no provider connection."""
from pathlib import Path
import tempfile
from concurrent.futures import ThreadPoolExecutor
import unittest

from simmer_master.sim_catalog_history_store import (CATALOGUE_OBSERVED, PRICE_CIVIL, PRICE_OFFSET,
                                       SimCatalogHistoryStore)

CAPTURE = "2026-03-19T15:00:00Z"


def record(timestamp, yes=0.25, no=0.75):
    return {"timestamp": timestamp, "price_yes": yes, "price_no": no}


class HistoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.db = SimCatalogHistoryStore(self.directory)

    def append(self, points, *, dataset=PRICE_OFFSET, origin="provider_receipt", market_id="alpha",
               minutes=15, receipt="a", capture=CAPTURE):
        return self.db.append(dataset=dataset, origin=origin, market_id=market_id, interval_minutes=minutes,
                              captured_at=capture, receipt_sha256=receipt*64, points=points)

    def fetch(self, *, dataset=PRICE_OFFSET, origin="provider_receipt", market_id="alpha",
              minutes=15, start="2026-03-19T10:00:00Z", end="2026-03-19T12:00:00Z", **extra):
        return self.db.read_range(dataset=dataset, origin=origin, market_id=market_id,
                                  interval_minutes=minutes,start=start,end=end,**extra)

    def test_isolation_for_civil_offset_market_interval_origin_and_catalogue_capture(self):
        utc = record("2026-03-19T11:00:00Z")
        local = record("2026-03-19 11:00:00")
        self.append([utc])
        self.append([local],dataset=PRICE_CIVIL)
        self.append([utc],market_id="beta")
        self.append([utc],minutes=5)
        self.append([utc],origin="fixture")
        self.append([{"timestamp":CAPTURE,"external_price_yes":0,"volume_24h":None}],
                    dataset=CATALOGUE_OBSERVED,minutes=None)
        result = self.fetch()
        self.assertEqual(len(result["observations"]),1)
        self.assertEqual(result["timestamp_basis"],"offset_attested")
        self.assertIsNone(result["scope_venue"])
        self.assertFalse(result["provider_coverage_attested"])
        result = self.fetch(dataset=PRICE_CIVIL,start="2026-03-19 10:00:00",end="2026-03-19 12:00:00")
        self.assertEqual(result["observations"][0]["point"]["timestamp"],local["timestamp"])
        self.assertEqual(result["observations"][0]["axis"],local["timestamp"])
        self.assertEqual(result["timestamp_basis"],"provider_offset_not_attested")
        result = self.fetch(dataset=CATALOGUE_OBSERVED,minutes=None,start="2026-03-19T14:00:00Z",
                            end="2026-03-19T16:00:00Z")
        self.assertEqual(result["scope_venue"],"sim")
        self.assertEqual(result["timestamp_basis"],"local_observation_utc")
        self.assertEqual(result["observations"][0]["point"]["external_price_yes"],0)
        self.assertIsNone(result["observations"][0]["point"]["volume_24h"])
        self.assertNotIn("seconds_to_resolution",result["observations"][0]["point"])

    def test_normalizes_explicit_offsets_and_retains_nanoseconds_in_half_open_range(self):
        self.append([record("2026-03-19T11:00:00.000000001+01:00",yes=None,no=0),
                     record("2026-03-19T10:00:00.000000002Z"),
                     record("2026-03-19T12:00:00Z")])
        result = self.fetch(end="2026-03-19T10:00:00.000000002Z")
        self.assertEqual(len(result["observations"]),1)
        observed, = result["observations"]
        self.assertEqual(observed["axis"],"2026-03-19T10:00:00.000000001Z")
        self.assertEqual(observed["point"]["timestamp"],"2026-03-19T11:00:00.000000001+01:00")
        self.assertIsNone(observed["point"]["price_yes"])
        self.assertEqual(observed["point"]["price_no"],0)

    def test_append_atomic_duplicate_receipt_conflict_and_no_removal(self):
        a,b = record("2026-03-19T10:00:00Z"),record("2026-03-19T11:00:00Z")
        self.assertEqual(self.append([a,b]),{"inserted":2,"duplicate_receipt":False,"lineage_links_added":2})
        self.assertEqual(self.append([a,b]),{"inserted":0,"duplicate_receipt":True,"lineage_links_added":0})
        with self.assertRaises(ValueError):
            self.append([a])
        with self.assertRaises(ValueError):
            self.append([b,a],receipt="d")
        self.append([],receipt="b")
        self.append([a],receipt="c")
        self.db = SimCatalogHistoryStore(self.directory)
        rows=self.fetch()["observations"]
        self.assertEqual(len(rows),2)
        self.assertEqual([x["receipt_sha256"][0] for x in rows],["a","a"])
        self.assertEqual([x["receipt_count"] for x in rows],[2,1])

    def test_overlap_collapses_canonical_point_but_keeps_raw_receipt_lineage_and_corrections(self):
        time = "2026-03-19T10:00:00Z"
        self.append([record(time,yes=0,no=1),record("2026-03-19T11:00:00Z")],receipt="a")
        overlap = self.append([record("2026-03-19T11:00:00+01:00",yes=0.0,no=1.0)],receipt="b",
                              capture="2026-03-19T16:00:00Z")
        self.assertEqual(overlap,{"inserted":0,"duplicate_receipt":False,"lineage_links_added":1})
        corrected = self.append([record(time,yes=0.125,no=0.875)],receipt="c")
        self.assertEqual(corrected["inserted"],1)
        result = self.fetch()
        self.assertEqual(len(result["observations"]),3)
        values = {item["point"]["price_yes"]: item for item in result["observations"]}
        self.assertEqual(values[0]["receipt_count"],2)
        self.assertEqual(values[0.125]["receipt_count"],1)
        self.assertEqual([item["receipt_sha256"][0] for item in values[0]["lineage"]],["a","b"])
        self.assertEqual([item["raw_timestamp"] for item in values[0]["lineage"]],
                         [time,"2026-03-19T11:00:00+01:00"])
        self.assertEqual([item["stored_capture_utc"] for item in values[0]["lineage"]],
                         ["2026-03-19T15:00:00.000000000Z","2026-03-19T16:00:00.000000000Z"])
        self.assertNotEqual(values[0]["value_sha256"],values[0.125]["value_sha256"])

    def test_local_keyset_preserves_equal_timestamp_revisions_and_scope(self):
        stamp = "2026-03-19T10:00:00Z"
        self.append([record(stamp,yes=0.10)],receipt="a")
        self.append([record(stamp,yes=0.20)],receipt="b")
        self.append([record(stamp,yes=0.30)],receipt="c")
        first = self.fetch(limit=1)
        second = self.fetch(limit=1,local_after=first["local_after"])
        third = self.fetch(limit=1,local_after=second["local_after"])
        self.assertEqual({x["observations"][0]["point"]["price_yes"] for x in (first,second,third)},
                         {0.10,0.20,0.30})
        self.assertIsNone(third["local_after"])
        for params in ({"market_id":"beta"}, {"minutes":5}, {"origin":"fixture"},
                       {"end":"2026-03-19T11:00:00Z"}):
            with self.assertRaises(ValueError):
                self.fetch(local_after=first["local_after"], **params)

    def test_lineage_preview_and_bounded_exact_point_lineage(self):
        a = record("2026-03-19T10:00:00Z")
        for receipt in "abcdef":
            self.append([a],receipt=receipt)
        row, = self.fetch()["observations"]
        self.assertEqual(row["receipt_count"],6)
        self.assertTrue(row["lineage_truncated"])
        self.assertEqual(len(row["lineage"]),4)
        args={"dataset":PRICE_OFFSET,"origin":"provider_receipt","market_id":"alpha","interval_minutes":15,
              "axis":row["axis"],"value_sha256":row["value_sha256"],"limit":4}
        first = self.db.read_lineage(**args)
        second = self.db.read_lineage(**args,after_receipt=first["local_after_receipt"])
        self.assertEqual([r["receipt_sha256"][0] for r in first["lineage"]+second["lineage"]],list("abcdef"))
        self.assertIsNone(second["local_after_receipt"])
        self.assertEqual(self.db.read_lineage(**{**args,"market_id":"wrong"})["lineage"],[])

    def test_cross_time_basis_unknown_offset_or_inferred_data_rejected(self):
        with self.assertRaises(ValueError):
            self.append([record("2026-03-19T11:00:00-00:00")])
        with self.assertRaises(ValueError):
            self.append([record("2026-03-19 11:00:00")])
        with self.assertRaises(ValueError):
            self.append([record("2026-03-19T11:00:00Z")],dataset=PRICE_CIVIL)
        with self.assertRaises(ValueError):
            self.fetch(dataset=PRICE_CIVIL)
        with self.assertRaises(ValueError):
            self.fetch(start="2026-03-19 10:00:00",end="2026-03-19 11:00:00")
        with self.assertRaises(ValueError):
            self.append([{"timestamp":"2026-03-19T10:00:00Z","volume_24h":1}],
                        dataset=CATALOGUE_OBSERVED,minutes=None)
        with self.assertRaises(ValueError):
            self.append([record("2026-03-19T11:00:00Z",yes=True)])
        with self.assertRaises(ValueError):
            self.append([{**record("2026-03-19T11:00:00Z"),"liquidity":12}])

    def test_concurrent_idempotent_insert(self):
        a = record("2026-03-19T10:00:00Z")
        with ThreadPoolExecutor(4) as threads:
            results = list(threads.map(lambda _: self.append([a]), range(4)))
        self.assertEqual([0,0,0,1],sorted(r["inserted"] for r in results))
        self.assertEqual(len(self.fetch()["observations"]),1)

    def test_rejects_nonprivate_directory_symlink_and_database_permissions(self):
        child = self.directory/"public"
        child.mkdir(mode=0o755)
        with self.assertRaises(ValueError):
            SimCatalogHistoryStore(child)
        alias = self.directory/"alias"
        alias.symlink_to(child)
        with self.assertRaises(ValueError):
            SimCatalogHistoryStore(alias)
        self.db.path.chmod(0o644)
        with self.assertRaises(ValueError):
            self.fetch()
