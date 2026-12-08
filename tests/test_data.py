import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import data


class ConsumptionFetchingTests(unittest.TestCase):
    def test_fetch_consumption_follows_all_pages(self):
        first = Mock()
        first.json.return_value = {"results": [{"consumption": 1}], "next": "https://api.octopus.energy/page=2"}
        second = Mock()
        second.json.return_value = {"results": [{"consumption": 2}], "next": None}
        credentials = ("key", "mpan", "serial")

        with patch.object(data.requests, "get", side_effect=[first, second]) as get:
            records = data.fetch_consumption("start", "end", credentials)

        self.assertEqual(records, [{"consumption": 1}, {"consumption": 2}])
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs["params"]["period_from"], "start")
        self.assertEqual(get.call_args_list[1].kwargs["params"], None)
        self.assertEqual(get.call_args_list[1].kwargs["auth"], ("key", ""))

    def test_last_week_uses_london_midnights_across_spring_clock_change(self):
        with patch.object(data, "fetch_consumption", return_value=[]) as fetch:
            data.get_last_week_consumption(("key", "mpan", "serial"), today=date(2026, 4, 1))
        self.assertEqual(fetch.call_args.args[:2], ("2026-03-25T00:00:00Z", "2026-03-31T23:00:00Z"))

    def test_rejects_malformed_api_page(self):
        response = Mock()
        response.json.return_value = {"next": None}
        with patch.object(data.requests, "get", return_value=response):
            with self.assertRaisesRegex(ValueError, "results must be a list"):
                data.fetch_consumption("start", "end", ("key", "mpan", "serial"))

    def test_last_week_uses_london_midnights_across_autumn_clock_change(self):
        with patch.object(data, "fetch_consumption", return_value=[]) as fetch:
            data.get_last_week_consumption(("key", "mpan", "serial"), today=date(2026, 10, 29))
        self.assertEqual(fetch.call_args.args[:2], ("2026-10-21T23:00:00Z", "2026-10-29T00:00:00Z"))


if __name__ == "__main__":
    unittest.main()
