import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from consumption import get_tariff_for_hour, process_consumption_data


def reading(start, consumption=1):
    return {"interval_start": start, "interval_end": start, "consumption": consumption}


class TariffCalculationTests(unittest.TestCase):
    def test_all_local_hours_have_one_tariff_and_boundary_rates(self):
        self.assertEqual([get_tariff_for_hour(hour)["rate"] for hour in range(24)],
                         [28.80] * 4 + [14.12] * 3 + [28.80] * 6
                         + [14.12] * 3 + [43.19] * 3 + [28.80] * 3 + [14.12] * 2)

    def test_summer_readings_use_local_hour_and_date(self):
        rows = process_consumption_data(
            [reading("2026-07-01T05:00:00Z"), reading("2026-07-01T06:00:00Z"),
             reading("2026-07-01T23:00:00Z")],
            flat_rate=30.0,
        )
        self.assertEqual(rows["hour"].tolist(), [6, 7, 0])
        self.assertEqual(rows["date"].tolist(), [date(2026, 7, 1), date(2026, 7, 1), date(2026, 7, 2)])
        self.assertEqual(rows["rate_pence_per_kwh"].tolist(), [14.12, 28.80, 28.80])
        self.assertEqual(rows["period"].tolist(), ["Shoulder (14.12p)", "Mid-peak (28.80p)", "Off-peak (28.80p)"])
        self.assertAlmostEqual(rows.loc[0, "cost_new"], 0.1412)
        self.assertAlmostEqual(rows.loc[0, "cost_flat"], 0.30)
        self.assertAlmostEqual(rows.loc[0, "savings"], 0.1588)

    def test_autumn_repeated_hour_keeps_both_readings(self):
        rows = process_consumption_data(
            [reading("2026-10-25T00:00:00Z"), reading("2026-10-25T01:00:00Z")]
        )
        self.assertEqual(rows["hour"].tolist(), [1, 1])
        self.assertEqual(rows["date"].tolist(), [date(2026, 10, 25)] * 2)
        self.assertEqual(rows["rate_pence_per_kwh"].tolist(), [28.80, 28.80])
        self.assertEqual(rows["consumption"].sum(), 2)

    def test_spring_skips_nonexistent_local_hour(self):
        rows = process_consumption_data(
            [reading("2026-03-29T00:00:00Z"), reading("2026-03-29T01:00:00Z")]
        )
        self.assertEqual(rows["hour"].tolist(), [0, 2])
        self.assertEqual(rows["date"].tolist(), [date(2026, 3, 29)] * 2)

    def test_rejects_missing_or_invalid_readings(self):
        invalid_records = [
            [],
            [{}],
            [reading("not-a-date")],
            [reading("2026-12-01T00:00:00")],
            [reading(123)],
            [reading("2026-12-01T00:00:00Z", "not-a-number")],
            [reading("2026-12-01T00:00:00Z", float("inf"))],
            [reading("2026-12-01T00:00:00Z", -1)],
        ]
        for records in invalid_records:
            with self.subTest(records=records), self.assertRaises(ValueError):
                process_consumption_data(records)

    def test_interval_end_is_optional(self):
        rows = process_consumption_data(
            [{"interval_start": "2026-12-01T00:00:00Z", "consumption": 1}]
        )
        self.assertEqual(rows["consumption"].tolist(), [1])


if __name__ == "__main__":
    unittest.main()
