from datetime import date, timedelta
from unittest.mock import patch

import pytest

import main
import reading_cache
from data import get_demo_consumption
from periods import DateRange

CREDENTIALS = ("secret-token", "meter-id", "serial-id")


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(reading_cache, "CACHE_ROOT", tmp_path)
    return tmp_path


def load(selected, **kwargs):
    return main.load_live_readings(selected, CREDENTIALS, main.demo_catalogue(), **kwargs)


@pytest.mark.parametrize("day, expected", [
    pytest.param(date(2026, 3, 29), 46, id="spring"),
    pytest.param(date(2026, 10, 25), 50, id="autumn"),
])
def test_complete_day_reused_without_api(cache_dir, day, expected, capsys):
    selected = DateRange(day, day + timedelta(days=1))
    with patch.object(main, "get_consumption", return_value=get_demo_consumption(selected)) as fetch:
        first = load(selected)
        second = load(selected)
    assert fetch.call_count == 1
    assert len(second) == expected
    assert first.equals(second)
    assert "1/1 days available" in capsys.readouterr().err
    stored = next(cache_dir.rglob("*.json"))
    for private_value in CREDENTIALS:
        assert private_value not in str(stored) + stored.read_text()


def test_only_missing_ranges_downloaded(cache_dir):
    selected = DateRange(date(2026, 5, 1), date(2026, 5, 6))
    middle = DateRange(date(2026, 5, 3), date(2026, 5, 4))

    def download(period, credentials, progress):
        return get_demo_consumption(period)

    with patch.object(main, "get_consumption", side_effect=download) as fetch:
        load(middle)
        rows = load(selected)
    assert [call.args[0] for call in fetch.call_args_list[1:]] == [
        DateRange(selected.start, middle.start), DateRange(middle.end, selected.end)
    ]
    assert len(rows) == 5 * 48


def test_incomplete_days_retried_and_refresh_replaces_old_data(cache_dir):
    selected = DateRange(date(2026, 2, 1), date(2026, 2, 3))
    records = get_demo_consumption(selected)
    corrected = [dict(record, consumption=1) for record in records]
    with patch.object(main, "get_consumption", side_effect=[
        records[:-1], records[48:], corrected, records, corrected[:-1], corrected[48:]
    ]) as fetch:
        assert len(load(selected)) == 95
        assert len(load(selected)) == 96
        assert fetch.call_args.args[0].start == date(2026, 2, 2)
        load(selected, refresh=True)
        assert load(selected, no_cache=True)["consumption"].sum() != 96
        assert load(selected)["consumption"].sum() == 96
        load(selected, refresh=True)
        assert load(selected)["consumption"].sum() == 96
        assert fetch.call_count == 6


def test_bad_cache_and_other_meter_are_misses(cache_dir):
    selected = DateRange(date(2026, 1, 1), date(2026, 1, 2))
    with patch.object(main, "get_consumption", return_value=get_demo_consumption(selected)) as fetch:
        load(selected)
        next(cache_dir.rglob("*.json")).write_text("[broken")
        load(selected)
        main.load_live_readings(selected, ("secret-token", "meter-id", "new"), main.demo_catalogue())
    assert fetch.call_count == 3


def test_malformed_download_never_cached(cache_dir):
    selected = DateRange(date(2026, 1, 1), date(2026, 1, 2))
    records = get_demo_consumption(selected)
    records[1]["consumption"] = -1
    with patch.object(main, "get_consumption", return_value=records), pytest.raises(ValueError):
        load(selected)
    assert not list(cache_dir.iterdir())


def test_cli_shows_download_then_cache_hit(cache_dir, capsys, api_response):
    selected = DateRange(date(2025, 1, 1), date(2025, 1, 2))
    records = get_demo_consumption(selected)
    pages = [
        api_response(dict(count=48, results=records[:24], next="https://api.octopus.energy/page2")),
        api_response(dict(count=48, results=records[24:], next=None)),
    ]
    with (
        patch.object(main, "load_credentials", return_value=CREDENTIALS),
        patch.object(main, "discover_tariffs", return_value=main.demo_catalogue()) as tariffs,
        patch("data.requests.get", side_effect=pages) as get,
        patch.object(main, "render_report"),
    ):
        args = ["--from", "2025-01-01", "--to", "2025-01-01"]
        main.main(args)
        first = capsys.readouterr()
        main.main(args)
        second = capsys.readouterr()
    assert get.call_args_list[0].kwargs["params"]["page_size"] == 1500
    assert "Page 1 · 24/48" in first.err and "Page 2 · 48/48" in first.err
    assert "1/1 days available" in second.err and "Downloading" not in second.err
    assert get.call_count == 2 and tariffs.call_count == 2
