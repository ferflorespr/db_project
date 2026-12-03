from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "streamlit"))

from breadcrumb_utils import (
    associate_pings,
    fetch_all_pages,
    geojson_point,
    parse_interval,
)
from dao.vehicle import VehicleDao


class BreadcrumbUtilsTests(unittest.TestCase):
    def test_parse_interval_normalizes_offsets_and_accepts_equal_bounds(self):
        start, end, from_ts, to_ts = parse_interval(
            "2026-12-02T08:30:00-04:00",
            "2026-12-02T12:30:00Z",
        )

        self.assertEqual(start, end)
        self.assertEqual(from_ts, "2026-12-02T12:30:00Z")
        self.assertEqual(to_ts, "2026-12-02T12:30:00Z")

    def test_parse_interval_rejects_missing_timezone_and_reversed_range(self):
        with self.assertRaisesRegex(ValueError, "include a timezone"):
            parse_interval("2026-12-02T08:30:00", "2026-12-02T09:30:00Z")
        with self.assertRaisesRegex(ValueError, "later than start"):
            parse_interval("2026-12-02T09:30:00Z", "2026-12-02T08:30:00Z")

    def test_associate_pings_marks_unique_ambiguous_and_unmatched(self):
        pings = [
            {"ping_id": 4, "ts": "2026-12-02T10:01:00Z"},
            {"ping_id": 3, "ts": "2026-12-02T09:30:00Z"},
            {"ping_id": 1, "ts": "2026-12-02T08:00:00Z"},
        ]
        trips = [
            {
                "trip_id": 10,
                "start_ts": "2026-12-02T08:00:00Z",
                "end_ts": "2026-12-02T09:30:00Z",
            },
            {
                "trip_id": 11,
                "start_ts": "2026-12-02T09:30:00Z",
                "end_ts": "2026-12-02T10:00:00Z",
            },
        ]

        result = associate_pings(pings, trips)

        self.assertEqual([ping["ping_id"] for ping in result], [1, 3, 4])
        self.assertEqual(result[0]["trip_id"], 10)
        self.assertEqual(result[0]["trip_status"], "assigned")
        self.assertEqual(result[1]["associated_trip_ids"], [10, 11])
        self.assertEqual(result[1]["trip_status"], "ambiguous")
        self.assertEqual(result[2]["trip_status"], "unassigned")
        self.assertIsNone(result[2]["trip_id"])

    def test_associate_pings_handles_empty_and_single_ping_results(self):
        self.assertEqual(associate_pings([], []), [])
        result = associate_pings(
            [{"ping_id": 1, "ts": "2026-12-02T08:00:00Z"}],
            [],
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["trip_status"], "unassigned")

    def test_geojson_point_rejects_invalid_coordinates(self):
        self.assertEqual(
            geojson_point({"type": "Point", "coordinates": [-67.1, 18.2]}),
            [18.2, -67.1],
        )
        self.assertIsNone(
            geojson_point({"type": "Point", "coordinates": [181, 18.2]})
        )
        self.assertIsNone(
            geojson_point({"type": "LineString", "coordinates": [[-67.1, 18.2]]})
        )

    def test_fetch_all_pages_retrieves_every_page(self):
        pages = {
            0: [{"ping_id": 1}, {"ping_id": 2}],
            2: [{"ping_id": 3}],
        }
        offsets = []

        def get(_url, *, headers, params, timeout):
            offsets.append(params["offset"])
            return MagicMock(
                json=MagicMock(
                    return_value={
                        "vehicle_id": 7,
                        "count": 3,
                        "items": pages[params["offset"]],
                    }
                )
            )

        results = fetch_all_pages(
            "https://api.example/vehicles/7/pings",
            {},
            {},
            id_field="ping_id",
            expected_vehicle_id=7,
            page_size=2,
            get=get,
        )

        self.assertEqual(offsets, [0, 2])
        self.assertEqual([item["ping_id"] for item in results], [1, 2, 3])

    def test_fetch_all_pages_accepts_empty_results(self):
        get = MagicMock(
            return_value=MagicMock(
                json=MagicMock(
                    return_value={"vehicle_id": 7, "count": 0, "items": []}
                )
            )
        )

        results = fetch_all_pages(
            "https://api.example/vehicles/7/pings",
            {},
            {},
            id_field="ping_id",
            expected_vehicle_id=7,
            get=get,
        )

        self.assertEqual(results, [])
        get.assert_called_once()

    def test_fetch_all_pages_rejects_duplicate_records(self):
        def get(_url, *, headers, params, timeout):
            return MagicMock(
                json=MagicMock(
                    return_value={
                        "vehicle_id": 7,
                        "count": 2,
                        "items": [{"ping_id": 1}, {"ping_id": 1}],
                    }
                )
            )

        with self.assertRaisesRegex(ValueError, "duplicate"):
            fetch_all_pages(
                "https://api.example/vehicles/7/pings",
                {},
                {},
                id_field="ping_id",
                expected_vehicle_id=7,
                get=get,
            )


class VehicleTripOverlapTests(unittest.TestCase):
    def test_trip_query_selects_ranges_overlapping_requested_interval(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {"n": 0}
        cursor.fetchall.return_value = []
        connection = MagicMock()
        connection.cursor.return_value = cursor
        pool = MagicMock()
        pool.getconn.return_value = connection

        dao = object.__new__(VehicleDao)
        dao.pool = pool
        from_ts = datetime(2026, 12, 2, 8, 0)
        to_ts = datetime(2026, 12, 2, 10, 0)

        dao.get_vehicle_trips(
            7,
            limit=100,
            offset=0,
            from_ts=from_ts,
            to_ts=to_ts,
        )

        queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(all("end_ts >= %s" in query for query in queries))
        self.assertTrue(all("start_ts <= %s" in query for query in queries))
        self.assertFalse(any("start_ts >= %s" in query for query in queries))
        self.assertFalse(any("end_ts <= %s" in query for query in queries))
        pool.putconn.assert_called_once_with(connection)


if __name__ == "__main__":
    unittest.main()
