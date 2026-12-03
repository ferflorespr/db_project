from __future__ import annotations

import asyncio
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from dao.location_pings import LocationPingDao
from handler.location_pings import LocationPingHandler
from main import app


class DailyPingCountDaoTests(unittest.TestCase):
    def test_groups_by_utc_calendar_date_and_counts_missing_timestamps(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [
            {"ping_date": date(2025, 1, 1), "ping_count": 2},
            {"ping_date": date(2025, 1, 2), "ping_count": 1},
        ]
        cursor.fetchone.return_value = {
            "total_count": 4,
            "missing_timestamp_count": 1,
        }
        cursor.__enter__.return_value = cursor
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value = cursor
        pool = MagicMock()
        pool.getconn.return_value = connection

        dao = object.__new__(LocationPingDao)
        dao.pool = pool

        daily_counts, total_count, missing_count = dao.get_daily_ping_counts()

        self.assertEqual(daily_counts, [
            {"ping_date": date(2025, 1, 1), "ping_count": 2},
            {"ping_date": date(2025, 1, 2), "ping_count": 1},
        ])
        self.assertEqual(sum(row["ping_count"] for row in daily_counts), 3)
        self.assertEqual(total_count, 4)
        self.assertEqual(missing_count, 1)
        aggregation_query = cursor.execute.call_args_list[0].args[0]
        self.assertIn("ts::date AS ping_date", aggregation_query)
        self.assertIn("WHERE ts IS NOT NULL", aggregation_query)
        self.assertIn("GROUP BY ts::date", aggregation_query)
        self.assertIn("ORDER BY ping_date", aggregation_query)
        pool.putconn.assert_called_once_with(connection)

    def test_empty_dataset_returns_no_daily_rows_and_zero_totals(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = []
        cursor.fetchone.return_value = {
            "total_count": 0,
            "missing_timestamp_count": 0,
        }
        cursor.__enter__.return_value = cursor
        connection = MagicMock()
        connection.__enter__.return_value = connection
        connection.cursor.return_value = cursor
        pool = MagicMock()
        pool.getconn.return_value = connection

        dao = object.__new__(LocationPingDao)
        dao.pool = pool

        self.assertEqual(dao.get_daily_ping_counts(), ([], 0, 0))


class DailyPingCountHandlerTests(unittest.TestCase):
    @patch("handler.location_pings.LocationPingDao")
    def test_response_exposes_utc_ordered_counts_and_missing_timestamp_total(self, dao_class):
        dao = dao_class.return_value
        dao.get_daily_ping_counts.return_value = (
            [
                {"ping_date": date(2025, 1, 1), "ping_count": 2},
                {"ping_date": date(2025, 1, 2), "ping_count": 1},
            ],
            4,
            1,
        )

        result = LocationPingHandler().get_daily_ping_counts()

        self.assertEqual(result, {
            "timezone": "UTC",
            "items": [
                {"date": "2025-01-01", "ping_count": 2},
                {"date": "2025-01-02", "ping_count": 1},
            ],
            "timestamped_ping_count": 3,
            "missing_timestamp_count": 1,
            "total_ping_count": 4,
        })
        dao.close.assert_called_once()

    @patch("handler.location_pings.LocationPingDao")
    def test_response_handles_empty_dataset(self, dao_class):
        dao = dao_class.return_value
        dao.get_daily_ping_counts.return_value = ([], 0, 0)

        result = LocationPingHandler().get_daily_ping_counts()

        self.assertEqual(result["items"], [])
        self.assertEqual(result["timestamped_ping_count"], 0)
        self.assertEqual(result["total_ping_count"], 0)
        dao.close.assert_called_once()

    @patch("handler.location_pings.LocationPingDao")
    def test_api_route_returns_business_layer_daily_counts(self, dao_class):
        dao = dao_class.return_value
        dao.get_daily_ping_counts.return_value = (
            [{"ping_date": date(2025, 1, 1), "ping_count": 1}],
            1,
            0,
        )

        route = next(
            route
            for route in app.routes
            if route.path == "/api/v1/location-pings/daily-counts"
        )
        result = asyncio.run(route.endpoint())

        self.assertEqual(result["timezone"], "UTC")
        self.assertEqual(result["items"], [
            {"date": "2025-01-01", "ping_count": 1}
        ])
        dao.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
