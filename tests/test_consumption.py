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
    assert rows.loc[0, "cost_cosy"] == pytest.approx(0.1412, rel=0, abs=1e-7)
    assert rows.loc[0, "cost_flat"] == pytest.approx(0.30, rel=0, abs=1e-7)
    assert rows.loc[0, "savings"] == pytest.approx(-0.1588, rel=0, abs=1e-7)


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
    records = [dict(record, interval_end="2026-12-01T00:30:00Z") for record in records]
    with pytest.raises(ValueError):
        process_consumption_data(records)


def test_interval_end_is_required():
    with pytest.raises(ValueError, match="interval_end"):
        process_consumption_data(
            [{"interval_start": "2026-12-01T00:00:00Z", "consumption": 1}]
        )


@pytest.mark.parametrize("end", [
    pytest.param("2026-12-01T00:00:00Z", id="zero-duration"),
    pytest.param("2026-11-30T23:30:00Z", id="backwards"),
    pytest.param("2026-12-01T01:00:00Z", id="hourly"),
    pytest.param("2026-12-01T00:30:00", id="naive-end"),
    pytest.param("bad", id="invalid-end"),
])
def test_malformed_interval_is_rejected(reading, end):
    record = reading("2026-12-01T00:00:00Z")
    record["interval_end"] = end
    with pytest.raises(ValueError, match="interval"):
        process_consumption_data([record])


def test_conflicting_duplicate_instant_with_different_offsets_is_rejected(reading):
    with pytest.raises(ValueError, match="Conflicting consumption readings"):
        process_consumption_data([
            reading("2026-07-01T00:00:00Z", 1), reading("2026-07-01T01:00:00+01:00", 2)
        ])


def test_identical_duplicate_offsets_and_numeric_strings_are_counted_once(reading):
    rows = process_consumption_data([
        reading("2026-07-01T00:00:00Z", 1),
        reading("2026-07-01T01:00:00+01:00", "1.000"),
    ])
    assert len(rows) == 1
    assert rows["consumption"].sum() == 1
    assert rows["cost_flat"].sum() == pytest.approx(0.2843, abs=1e-7)
    assert rows.attrs["duplicates_removed"] == 1


def test_duplicate_with_invalid_end_is_not_silently_dropped(reading):
    record = reading("2026-12-01T00:00:00Z")
    invalid = dict(record, interval_end="2026-12-01T01:00:00Z")
    with pytest.raises(ValueError, match="exactly 30 minutes"):
        process_consumption_data([record, invalid])


def test_misaligned_interval_is_rejected(reading):
    with pytest.raises(ValueError, match="half-hour boundary"):
        process_consumption_data([reading("2026-12-01T00:15:00Z")])


def test_api_overlap_is_trimmed_and_readings_sorted(reading):
    from periods import DateRange

    selected = DateRange(date(2026, 7, 1), date(2026, 7, 2))
    rows = process_consumption_data([
        reading("2026-07-01T23:00:00Z", 100),
        reading("2026-07-01T00:00:00Z", 2),
        reading("2026-06-30T23:00:00Z", 1),
        reading("2026-06-30T22:30:00Z", 100),
    ], date_range=selected)
    assert rows["consumption"].tolist() == [1, 2]
    assert rows["interval_start"].dt.tz is not None
    assert rows["interval_end"].dt.tz is not None


@pytest.mark.parametrize("day, expected", [
    pytest.param(date(2026, 3, 29), 46, id="spring"),
    pytest.param(date(2026, 10, 25), 50, id="autumn"),
])
def test_clock_change_coverage_is_complete(day, expected):
    from datetime import timedelta
    from consumption import summarize_consumption
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(day, day + timedelta(days=1))
    rows = process_consumption_data(get_demo_consumption(selected), date_range=selected)
    summary, _ = summarize_consumption(rows, selected)
    assert summary["complete"].all()
    assert summary["expected"].sum() == expected


def test_missing_days_are_not_zero(reading):
    from consumption import summarize_consumption
    from periods import DateRange

    selected = DateRange(date(2026, 12, 1), date(2026, 12, 4))
    rows = process_consumption_data([reading("2026-12-02T00:00:00Z", 0)])
    summary, _ = summarize_consumption(rows, selected)
    assert summary["received"].tolist() == [0, 1, 0]
    assert summary["consumption"].isna().tolist() == [True, False, True]
    assert summary.loc["2026-12-02", "consumption"] == 0
    assert summary["savings"].isna().all()


def test_monthly_totals_reconcile_with_leap_year():
    from consumption import summarize_consumption
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2024, 1, 1), date(2025, 1, 1))
    rows = process_consumption_data(get_demo_consumption(selected))
    summary, _ = summarize_consumption(rows, selected)
    assert len(summary) == 12
    assert summary["expected"].sum() == 366 * 48
    assert summary["complete"].all()
    assert summary["consumption"].sum() == pytest.approx(rows["consumption"].sum(), abs=1e-7)
    february = rows[rows["datetime"].dt.month == 2]
    feb_summary, _ = summarize_consumption(february, DateRange(date(2024, 2, 1), date(2024, 3, 1)))
    for column in ("consumption", "cost_cosy", "cost_flat", "savings"):
        assert summary.loc["2024-02", column] == pytest.approx(feb_summary[column].sum(), abs=1e-7)


def test_missing_month_remains_visible():
    from consumption import summarize_consumption
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2026, 1, 1), date(2026, 4, 1))
    rows = process_consumption_data(get_demo_consumption(selected))
    rows = rows.loc[rows["datetime"].dt.month != 2]
    summary, _ = summarize_consumption(rows, selected)
    assert summary.loc["2026-02", "received"] == 0
    assert summary.loc["2026-02", "expected"] == 28 * 48
    assert summary.loc["2026-02", ["consumption", "cost_cosy", "cost_flat"]].isna().all()


@pytest.mark.parametrize("day, slots", [
    pytest.param(date(2026, 3, 29), 46, id="spring"),
    pytest.param(date(2026, 10, 25), 50, id="autumn"),
])
def test_switching_cost_counts_one_london_day(day, slots):
    from datetime import timedelta
    from consumption import compare_offers, demo_catalogue, summarize_consumption
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(day, day + timedelta(days=1))
    catalogue = demo_catalogue()
    records = get_demo_consumption(selected)
    for record in records:
        record["consumption"] = 1
    rows = process_consumption_data(records, cosy=catalogue.cosy, flat_rate=None)
    summary, _ = summarize_consumption(rows, selected)
    costs, ranking, reference = compare_offers(summary, catalogue)
    assert reference.code == "DEMO-12"
    assert ranking[0].total == pytest.approx(slots * 0.27 + 0.48, abs=1e-7)
    assert costs["cosy_total"].sum() == pytest.approx(rows["cost_cosy"].sum() + 0.45, abs=1e-7)


def test_ranking_handles_ties_fees_and_both_savings_directions():
    from dataclasses import replace
    import pandas as pd
    from consumption import compare_offers, demo_catalogue

    catalogue = demo_catalogue()
    offers = tuple(replace(catalogue.offers[0], code=code, rates=(rate,) * 48,
                           standing_pence=standing, exit_fee_pence=fee)
                   for code, rate, standing, fee in [
                       ("C", 28, 100, 0), ("B", 30, 0, 0), ("A", 25, 50, 7500)
                   ])
    summary = pd.DataFrame([dict(consumption=10, days=1, cost_cosy=3.05, complete=True)])
    _, ranking, reference = compare_offers(summary, replace(catalogue, offers=offers))
    assert [r.offer.code for r in ranking] == ["A", "B", "C"]
    assert reference.code == "A"
    assert ranking[0].savings == pytest.approx(0.5, abs=1e-7)
    assert ranking[0].percent == pytest.approx(100 * 0.5 / 3.5, abs=1e-7)
    assert ranking[-1].savings == pytest.approx(-0.3, abs=1e-7)


def test_monthly_charges_follow_selected_days_across_leap_month():
    from consumption import compare_offers, demo_catalogue, summarize_consumption
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2024, 1, 30), date(2024, 3, 2))
    rows = process_consumption_data(get_demo_consumption(selected))
    summary, _ = summarize_consumption(rows, selected)
    costs, ranking, _ = compare_offers(summary, demo_catalogue())
    assert costs["days"].tolist() == [2, 29, 1]
    assert ranking[0].standing == pytest.approx(32 * 0.48, abs=1e-7)
    assert costs["savings"].sum() == pytest.approx(ranking[0].savings, abs=1e-7)
