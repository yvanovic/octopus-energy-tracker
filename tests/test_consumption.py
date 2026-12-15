from datetime import date

import pytest

from consumption import get_tariff_for_hour, process_consumption_data


def test_all_local_hours_have_one_tariff_and_boundary_rates():
    assert [get_tariff_for_hour(hour)["rate"] for hour in range(24)] == (
        [28.80] * 4
        + [14.12] * 3
        + [28.80] * 6
        + [14.12] * 3
        + [43.19] * 3
        + [28.80] * 3
        + [14.12] * 2
    )


def test_summer_readings_use_local_hour_and_date(reading):
    rows = process_consumption_data(
        [
            reading("2026-07-01T05:00:00Z"),
            reading("2026-07-01T06:00:00Z"),
            reading("2026-07-01T23:00:00Z"),
        ],
        flat_rate=30.0,
    )
    assert rows["hour"].tolist() == [6, 7, 0]
    assert rows["date"].tolist() == [date(2026, 7, 1), date(2026, 7, 1), date(2026, 7, 2)]
    assert rows["rate_pence_per_kwh"].tolist() == [14.12, 28.80, 28.80]
    assert rows["period"].tolist() == [
        "Shoulder (14.12p)", "Mid-peak (28.80p)", "Off-peak (28.80p)"
    ]
    assert rows.loc[0, "cost_new"] == pytest.approx(0.1412, rel=0, abs=1e-7)
    assert rows.loc[0, "cost_flat"] == pytest.approx(0.30, rel=0, abs=1e-7)
    assert rows.loc[0, "savings"] == pytest.approx(0.1588, rel=0, abs=1e-7)


def test_autumn_repeated_hour_keeps_both_readings(reading):
    rows = process_consumption_data(
        [reading("2026-10-25T00:00:00Z"), reading("2026-10-25T01:00:00Z")]
    )
    assert rows["hour"].tolist() == [1, 1]
    assert rows["date"].tolist() == [date(2026, 10, 25)] * 2
    assert rows["rate_pence_per_kwh"].tolist() == [28.80, 28.80]
    assert rows["consumption"].sum() == 2


def test_spring_skips_nonexistent_local_hour(reading):
    rows = process_consumption_data(
        [reading("2026-03-29T00:00:00Z"), reading("2026-03-29T01:00:00Z")]
    )
    assert rows["hour"].tolist() == [0, 2]
    assert rows["date"].tolist() == [date(2026, 3, 29)] * 2


@pytest.mark.parametrize(
    "records",
    [
        pytest.param([], id="empty"),
        pytest.param([{}], id="missing-fields"),
        pytest.param([{"interval_start": "not-a-date", "consumption": 1}], id="invalid-date"),
        pytest.param(
            [{"interval_start": "2026-12-01T00:00:00", "consumption": 1}],
            id="naive-date",
        ),
        pytest.param([{"interval_start": 123, "consumption": 1}], id="non-string-date"),
        pytest.param(
            [{"interval_start": "2026-12-01T00:00:00Z", "consumption": "not-a-number"}],
            id="non-numeric-consumption",
        ),
        pytest.param(
            [{"interval_start": "2026-12-01T00:00:00Z", "consumption": float("inf")}],
            id="infinite-consumption",
        ),
        pytest.param(
            [{"interval_start": "2026-12-01T00:00:00Z", "consumption": -1}],
            id="negative-consumption",
        ),
    ],
)
def test_rejects_missing_or_invalid_readings(records):
    with pytest.raises(ValueError):
        process_consumption_data(records)


def test_interval_end_is_optional():
    rows = process_consumption_data(
        [{"interval_start": "2026-12-01T00:00:00Z", "consumption": 1}]
    )
    assert rows["consumption"].tolist() == [1]
