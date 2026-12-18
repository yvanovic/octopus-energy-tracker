from datetime import date
from unittest.mock import patch

import pytest

import data


def test_fetch_consumption_follows_all_pages(api_response):
    first = api_response({
        "results": [{"consumption": 1}],
        "next": "https://api.octopus.energy/page=2",
    })
    second = api_response({"results": [{"consumption": 2}], "next": None})
    credentials = ("key", "mpan", "serial")

    with patch.object(data.requests, "get", side_effect=[first, second]) as get:
        records = data.fetch_consumption("start", "end", credentials)

    assert records == [{"consumption": 1}, {"consumption": 2}]
    assert get.call_count == 2
    assert get.call_args_list[0].kwargs["params"]["period_from"] == "start"
    assert "order_by" not in get.call_args_list[0].kwargs["params"]
    assert get.call_args_list[1].kwargs["params"] is None
    assert get.call_args_list[1].kwargs["auth"] == ("key", "")


@pytest.mark.parametrize(
    "today, expected_bounds",
    [
        pytest.param(
            date(2026, 4, 1),
            ("2026-03-25T00:00:00Z", "2026-03-31T23:00:00Z"),
            id="spring",
        ),
        pytest.param(
            date(2026, 10, 29),
            ("2026-10-21T23:00:00Z", "2026-10-29T00:00:00Z"),
            id="autumn",
        ),
    ],
)
def test_last_week_uses_london_midnights_across_clock_change(today, expected_bounds):
    with patch.object(data, "fetch_consumption", return_value=[]) as fetch:
        data.get_last_week_consumption(("key", "mpan", "serial"), today=today)
    assert fetch.call_args.args[:2] == expected_bounds


def test_rejects_malformed_api_page(api_response):
    response = api_response({"next": None})
    with patch.object(data.requests, "get", return_value=response):
        with pytest.raises(ValueError, match="results must be a list"):
            data.fetch_consumption("start", "end", ("key", "mpan", "serial"))


@pytest.mark.parametrize("day, count", [
    pytest.param(date(2026, 3, 29), 46, id="spring"),
    pytest.param(date(2026, 10, 25), 50, id="autumn"),
    pytest.param(date(2024, 2, 29), 48, id="leap-day"),
])
def test_demo_half_hours_cover_london_day(day, count):
    from datetime import timedelta
    from periods import DateRange, utc_midnight

    selected = DateRange(day, day + timedelta(days=1))
    records = data.get_demo_consumption(selected)
    assert len(records) == count
    assert records[0]["interval_start"] == data.api_timestamp(utc_midnight(selected.start))
    assert records[-1]["interval_end"] == data.api_timestamp(utc_midnight(selected.end))
    assert len({row["interval_start"] for row in records}) == count


def test_fetch_requests_unaggregated_intervals(api_response):
    response = api_response({"results": [], "next": None})
    with patch.object(data.requests, "get", return_value=response) as get:
        data.fetch_consumption("start", "end", ("key", "mpan", "serial"))
    assert "group_by" not in get.call_args.kwargs["params"]


def test_selected_month_fetches_london_midnights():
    from periods import DateRange

    selected = DateRange(date(2026, 7, 1), date(2026, 8, 1))
    with patch.object(data, "fetch_consumption", return_value=[]) as fetch:
        data.get_consumption(selected, ("key", "mpan", "serial"))
    assert fetch.call_args.args[:2] == ("2026-06-30T23:00:00Z", "2026-07-31T23:00:00Z")


def test_demo_has_daily_variation_in_every_month_of_2026():
    from collections import defaultdict
    from datetime import datetime
    from periods import DateRange

    daily_totals = defaultdict(float)
    records = data.get_demo_consumption(DateRange(date(2026, 1, 1), date(2027, 1, 1)))
    for record in records:
        local_day = datetime.fromisoformat(
            record["interval_start"].replace("Z", "+00:00")
        ).astimezone(data.LONDON).date()
        daily_totals[local_day] += record["consumption"]
    for month in range(1, 13):
        totals = [round(total, 3) for day, total in daily_totals.items() if day.month == month]
        assert len(set(totals)) > 1, f"Month {month} has identical daily usage"
    january = sum(total for day, total in daily_totals.items() if day.month == 1)
    july = sum(total for day, total in daily_totals.items() if day.month == 7)
    assert january > july
    assert all(record["consumption"] > 0 for record in records)


def test_demo_readings_are_repeatable_across_overlapping_ranges():
    from periods import DateRange

    month = DateRange(date(2026, 7, 1), date(2026, 8, 1))
    week = DateRange(date(2026, 7, 6), date(2026, 7, 13))
    records = data.get_demo_consumption(month)
    assert records == data.get_demo_consumption(month)
    start = data.api_timestamp(data.utc_midnight(week.start))
    end = data.api_timestamp(data.utc_midnight(week.end))
    assert [row for row in records if start <= row["interval_start"] < end] == (
        data.get_demo_consumption(week)
    )


def test_newest_first_pages_produce_complete_chronological_report(api_response):
    from consumption import process_consumption_data, summarize_consumption
    from periods import DateRange

    selected = DateRange(date(2026, 11, 1), date(2026, 11, 2))
    expected = data.get_demo_consumption(selected)
    newest_first = list(reversed(expected))
    pages = [
        api_response({'results': newest_first[:24], 'next': 'https://api.octopus.energy/page=2'}),
        api_response({'results': newest_first[24:], 'next': None}),
    ]
    with patch.object(data.requests, 'get', side_effect=pages):
        records = data.get_consumption(selected, ('key', 'mpan', 'serial'))
    rows = process_consumption_data(records, date_range=selected)
    summary, _ = summarize_consumption(rows, selected)
    assert rows['interval_start'].is_monotonic_increasing
    assert rows['consumption'].tolist() == [row['consumption'] for row in expected]
    assert summary['complete'].all()
    assert summary['received'].sum() == 48
    assert rows.attrs['duplicates_removed'] == 0
