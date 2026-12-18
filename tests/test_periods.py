from datetime import date

import pytest

from periods import select_date_range


@pytest.mark.parametrize(
    "options, start, end, partial, granularity",
    [
        pytest.param({}, date(2026, 12, 10), date(2026, 12, 17), False, "daily", id="default-week"),
        pytest.param({"month": "2024-02"}, date(2024, 2, 1), date(2024, 3, 1), False, "daily", id="leap-month"),
        pytest.param({"year": "2024"}, date(2024, 1, 1), date(2025, 1, 1), False, "monthly", id="leap-year"),
        pytest.param({"month": "2026-12"}, date(2026, 12, 1), date(2026, 12, 17), True, "daily", id="current-month"),
        pytest.param({"year": "2026"}, date(2026, 1, 1), date(2026, 12, 17), True, "monthly", id="current-year"),
        pytest.param({"last_12_months": True}, date(2025, 12, 1), date(2026, 12, 1), False, "monthly", id="last-12-months"),
        pytest.param({"start": "2026-01-31", "end": "2026-02-01"}, date(2026, 1, 31), date(2026, 2, 2), False, "daily", id="inclusive-custom"),
        pytest.param({"start": "2026-12-01", "end": "2027-01-01"}, date(2026, 12, 1), date(2026, 12, 17), True, "daily", id="custom-clamped"),
        pytest.param({"start": "2026-11-01", "end": "2026-12-02"}, date(2026, 11, 1), date(2026, 12, 3), False, "monthly", id="32-days"),
    ],
)
def test_date_selection(options, start, end, partial, granularity):
    result = select_date_range(today=date(2026, 12, 17), **options)
    assert (result.start, result.end, result.partial, result.granularity) == (
        start, end, partial, granularity
    )


@pytest.mark.parametrize("options", [
    pytest.param({"month": "2026-13"}, id="invalid-month"),
    pytest.param({"month": "2026-2"}, id="month-format"),
    pytest.param({"year": "26"}, id="year-format"),
    pytest.param({"year": "2027"}, id="future-year"),
    pytest.param({"year": "9999"}, id="calendar-overflow"),
    pytest.param({"start": "2026-12-17", "end": "2026-12-18"}, id="no-complete-days"),
    pytest.param({"start": "2026-12-10"}, id="missing-end"),
    pytest.param({"end": "2026-12-10"}, id="missing-start"),
    pytest.param({"start": "2026-12-10", "end": "2026-12-01"}, id="reversed"),
    pytest.param({"start": "2026-02-30", "end": "2026-03-01"}, id="invalid-date"),
    pytest.param({"month": "2026-01", "year": "2026"}, id="conflicting-selectors"),
    pytest.param({"month": "2026-01", "end": "2026-01-31"}, id="stray-end"),
])
def test_invalid_date_selection(options):
    with pytest.raises(ValueError):
        select_date_range(today=date(2026, 12, 17), **options)


def test_first_day_of_month_has_no_completed_days():
    with pytest.raises(ValueError, match="completed day"):
        select_date_range(month="2026-12", today=date(2026, 12, 1))


def test_last_twelve_months_crosses_year_boundary():
    result = select_date_range(last_12_months=True, today=date(2026, 1, 5))
    assert (result.start, result.end) == (date(2025, 1, 1), date(2026, 1, 1))
