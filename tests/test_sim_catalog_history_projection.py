from datetime import datetime, timedelta, timezone
from decimal import Decimal

import unittest

from simmer_master.rest_reads import ProviderError
from simmer_master.sim_catalog_history_projection import project_history


def point(stamp="2026-01-03T00:00:00Z", yes=Decimal(".63"), no=Decimal(".12")):
    return {"timestamp": stamp, "price_yes": yes, "price_no": no, "settled": True}


def payload(points):
    return {"market_id": "known-id", "interval_minutes": 15, "points": points}


class HistoryProjectionTests(unittest.TestCase):
    def test_independent_prices_and_offset_are_exactly_scoped(self):
        result = project_history(payload([
            point(), point("2026-01-02T19:31:00-05:00", None, 0)
        ]), market_id="known-id")
        assert result["market_id"] == "known-id"
        assert result["interval_minutes"] == 15
        assert result["price_origin"] == "provider_external_price_history"
        assert result["observation_status"] == "observed"
        assert result["points"] == [
            {"timestamp": "2026-01-03T00:00:00Z", "price_yes": .63, "price_no": .12},
            {"timestamp": "2026-01-02T19:31:00-05:00", "price_yes": None, "price_no": 0.0},
        ]


    def test_empty_is_not_missing(self):
        result = project_history(payload([]), market_id="known-id")
        assert result["observation_status"] == "empty"
        assert result["points"] == []
        assert not result["page"]["truncated"]
        for bad in (None, {}, {"market_id": "known-id", "interval_minutes": 15}):
            with self.assertRaisesRegex(ProviderError, "could not be verified"):
                project_history(bad, market_id="known-id")


    def test_truncated_prefix_never_ignores_invalid_data_after_cutoff(self):
        start = datetime(2026, 1, 3, tzinfo=timezone.utc)
        values = [point((start + timedelta(minutes=15*i)).isoformat()) for i in range(201)]
        result = project_history(payload(values), market_id="known-id")
        assert result["observation_status"] == "output_truncated"
        assert result["provider_points_received"] == 201
        assert len(result["points"]) == 200
        assert result["page"]["truncated"] and result["page"]["next_cursor"] is None
        values[-1] = point("2026-01-03T00:00:00Z")
        with self.assertRaises(ProviderError):
            project_history(payload(values), market_id="known-id")



    def test_actual_wire_without_offset_is_preserved_and_never_promoted_to_utc(self):
        points = [point("2026-01-03 00:00:00"), point("2026-01-03 00:01:00")]
        with self.assertRaises(ProviderError):
            project_history(payload(points), market_id="known-id")
        exact = project_history(payload(points), market_id="known-id", allow_offset_unattested=True)
        self.assertEqual(exact["timestamp_basis"], "provider_offset_not_attested")
        self.assertEqual([x["timestamp"] for x in exact["points"]], [x["timestamp"] for x in points])
        for bad in ([points[1], points[0]], [points[0], point("2026-01-03T02:00:00Z")],
                    [point("2026-02-31 00:00:00")]):
            with self.assertRaises(ProviderError):
                project_history(payload(bad), market_id="known-id", allow_offset_unattested=True)

    def test_bad_identity_metadata_or_points_are_never_observations(self):
        for bad in [
            {"market_id": "wrong-id"},
            {"interval_minutes": True}, {"interval_minutes": 4}, {"interval_minutes": 1441},
            {"points": [point()] * 2201},
            {"points": [point(), point("2026-01-02T19:00:00-05:00")]},
            {"points": [point(), point("2026-01-02T18:59:59-05:00")]},
            {"points": [point("2026-01-03T00:00:00")]},
            {"points": [{"timestamp": "2026-01-03T00:00:00Z", "price_yes": 0}]},
            {"points": [point(yes=Decimal("NaN"))]},
            {"points": [point(yes=Decimal("1e-500"))]},
            {"points": [point(yes=Decimal("1.0001"))]},
            {"points": [point(yes=True)]},        ]:
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                project_history(payload([point()]) | bad, market_id="known-id")
