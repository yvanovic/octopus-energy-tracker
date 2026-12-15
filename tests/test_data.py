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
