from unittest.mock import patch

import pandas as pd
import pytest

import main


def test_demo_does_not_load_credentials_or_call_api():
    with (
        patch.object(main, "load_credentials") as credentials,
        patch.object(main, "get_consumption") as fetch,
        patch.object(main, "get_demo_consumption", return_value=[{"consumption": 1}]),
        patch.object(main, "process_consumption_data", return_value="processed"),
        patch.object(main, "render_report") as render,
    ):
        main.main(["--demo"])
    credentials.assert_not_called()
    fetch.assert_not_called()
    assert render.call_args.kwargs["demo"]
    assert len(render.call_args.args[1].offers) == 2


def test_custom_flat_rate_reaches_calculation_and_chart():
    with (
        patch.object(main, "get_demo_consumption", return_value=[{"consumption": 1}]),
        patch.object(main, "process_consumption_data", return_value="processed") as process,
        patch.object(main, "render_report") as render,
    ):
        main.main(["--demo", "--flat-rate-pence", "30.5"])
    assert render.call_args.args[1].offers[0].rates == (30.5,) * 48
    assert render.call_args.kwargs["unit_only"]
    assert process.call_args.kwargs["cosy"] == render.call_args.args[1].cosy


def test_nonpositive_flat_rate_is_rejected():
    with pytest.raises(SystemExit) as exit_context:
        main.main(["--demo", "--flat-rate-pence", "0"])
    assert exit_context.value.code == 2


def test_missing_credentials_exits_without_demo_fallback():
    with (
        patch.object(main, "load_credentials", side_effect=ValueError("Missing credentials")),
        patch.object(main, "get_demo_consumption") as demo,
        patch.object(main, "render_report") as render,
    ):
        with pytest.raises(SystemExit) as exit_context:
            main.main([])
    assert exit_context.value.code == 1
    demo.assert_not_called()
    render.assert_not_called()


def test_malformed_readings_exit_without_rendering(capsys):
    with (
        patch.object(main, "get_demo_consumption", return_value=[{"bad": "record"}]),
        patch.object(main, "render_report") as render,
        pytest.raises(SystemExit) as exit_context,
    ):
        main.main(["--demo"])
    assert exit_context.value.code == 1
    assert "interval_start" in capsys.readouterr().err
    render.assert_not_called()


def test_zero_consumption_report_uses_actual_date_span(reading, capsys):
    records = [
        reading("2026-12-01T00:00:00Z", consumption=0),
        reading("2026-12-03T00:00:00Z", consumption=0),
    ]
    daily_data = main.process_consumption_data(records)
    with patch.object(main.plt, "show"):
        main.render_report(daily_data, main.demo_catalogue())
    title = main.plt.gcf()._suptitle.get_text()
    output = capsys.readouterr().out
    assert "2026-12-01 to 2026-12-03" in title
    assert "Days with Readings:    2" in output
    assert "Savings unavailable" in output
    assert "missing usage is not zero" in output


def test_empty_report_is_rejected():
    with pytest.raises(ValueError, match="No consumption data"):
        main.render_report(pd.DataFrame(), main.demo_catalogue())


@pytest.mark.parametrize("args", [
    pytest.param(["--month", "2026-01", "--year", "2026"], id="conflict"),
    pytest.param(["--from", "2026-01-01"], id="missing-to"),
    pytest.param(["--to", "2026-01-01"], id="missing-from"),
    pytest.param(["--month", "2026-01", "--to", "2026-01-31"], id="stray-to"),
    pytest.param(["--year", "9999"], id="invalid-year"),
])
def test_invalid_cli_dates_fail_before_fetch(args):
    with patch.object(main, "load_credentials") as credentials:
        with pytest.raises(SystemExit) as error:
            main.main(args)
    assert error.value.code == 2
    credentials.assert_not_called()


def test_selected_month_is_passed_to_live_fetch():
    from datetime import date
    from periods import DateRange

    with (
        patch.object(main, "load_credentials", return_value=("key", "mpan", "serial")),
        patch.object(main, "discover_tariffs") as discover,
        patch.object(main, "get_consumption", return_value=[{"consumption": 1}]) as fetch,
        patch.object(main, "process_consumption_data", return_value="processed"),
        patch.object(main, "render_report"),
    ):
        discover.return_value.cosy.as_of = date(2026, 1, 5)
        main.main(["--month", "2024-02", "--no-cache"])
    fetch.assert_called_once_with(DateRange(date(2024, 2, 1), date(2024, 3, 1)), ("key", "mpan", "serial"), progress=main.download_progress)


@pytest.mark.parametrize("args, count, title", [
    pytest.param(["--month", "2024-02"], 29, "Daily", id="month"),
    pytest.param(["--year", "2024"], 12, "Monthly", id="year"),
])
def test_demo_report_chart_matches_printed_totals(args, count, title, capsys):
    with patch.object(main.plt, "show"):
        main.main(["--demo", *args])
    fig = main.plt.gcf()
    assert len(fig.axes[0].patches) == count
    assert title in fig.axes[0].get_title()
    total = sum(bar.get_height() for bar in fig.axes[0].patches)
    output = capsys.readouterr().out
    assert f"{total:.2f} kWh" in output
    assert "DEMO DATA" in fig._suptitle.get_text()
    assert "100.0%" in output
    cosy, fixed = [sum(bar.get_height() for bar in bars) for bars in fig.axes[1].containers]
    assert f"Cosy total: £{cosy:.2f}" in output
    first_offer = next(line for line in output.splitlines() if line.startswith("DEMO-"))
    assert f"{fixed:.2f}" in first_offer
    assert sum(bar.get_height() for bar in fig.axes[2].patches) == pytest.approx(cosy - fixed, abs=1e-7)


def test_complete_zero_consumption_has_no_percentage(capsys):
    from datetime import date
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2024, 2, 1), date(2024, 2, 2))
    records = get_demo_consumption(selected)
    for record in records:
        record["consumption"] = 0
    with patch.object(main.plt, "show"):
        main.render_report(main.process_consumption_data(records), main.demo_catalogue(), date_range=selected)
    output = capsys.readouterr().out
    assert "Cosy total: £0.45" in output
    assert "£0.04 (8.9%)" in output


def test_missing_half_hour_suppresses_savings(capsys):
    from datetime import date
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2024, 2, 1), date(2024, 2, 2))
    records = get_demo_consumption(selected)[1:]
    with patch.object(main.plt, "show"):
        main.render_report(main.process_consumption_data(records), main.demo_catalogue(), date_range=selected)
    output = capsys.readouterr().out
    assert "47/48" in output
    assert "Savings unavailable" in output
    assert not main.plt.gcf().axes[2].patches


def test_current_month_is_labelled_partial(capsys):
    from datetime import date
    from periods import select_date_range

    selected = select_date_range(month="2026-12", today=date(2026, 12, 17))
    with patch.object(main, "select_date_range", return_value=selected), patch.object(main.plt, "show"):
        main.main(["--demo", "--month", "2026-12"])
    assert "PARTIAL PERIOD" in capsys.readouterr().out
    assert "2026-12-01 to 2026-12-16" in main.plt.gcf()._suptitle.get_text()


def test_duplicate_readings_do_not_inflate_report_totals_or_coverage(capsys):
    from datetime import date
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2026, 12, 1), date(2026, 12, 2))
    records = get_demo_consumption(selected)
    expected_total = sum(record["consumption"] for record in records)
    processed = main.process_consumption_data(records + records[:10], date_range=selected)
    with patch.object(main.plt, "show"):
        main.render_report(processed, main.demo_catalogue(), date_range=selected)
    output = capsys.readouterr().out
    assert "48/48 (100.0%)" in output
    assert "Identical duplicate readings removed: 10" in output
    assert f"Consumption (observed): {expected_total:.2f} kWh" in output
    assert "Savings unavailable" not in output


def test_complete_day_keeps_savings_when_other_day_is_missing(capsys):
    from datetime import date
    from data import get_demo_consumption
    from periods import DateRange

    selected = DateRange(date(2026, 12, 1), date(2026, 12, 3))
    records = get_demo_consumption(DateRange(date(2026, 12, 1), date(2026, 12, 2)))
    rows = main.process_consumption_data(records, date_range=selected)
    expected_savings = rows["cost_cosy"].sum() + 0.45 - (rows["consumption"].sum() * 0.27 + 0.48)
    with patch.object(main.plt, 'show'):
        main.render_report(rows, main.demo_catalogue(), date_range=selected)
    output = capsys.readouterr().out
    first_day = next(line for line in output.splitlines() if line.startswith('2026-12-01 '))
    missing_day = next(line for line in output.splitlines() if line.startswith('2026-12-02 '))
    assert f'{expected_savings:.2f}' in first_day
    assert 'n/a' not in first_day
    assert 'n/a' in missing_day
    assert 'Savings unavailable for the full period' in output
    bars = main.plt.gcf().axes[2].patches
    assert len(bars) == 1
    assert bars[0].get_height() == pytest.approx(expected_savings, abs=1e-7)


@pytest.mark.parametrize("args", [
    pytest.param(["--standing-charge-pence", "20"], id="no-rate"),
    pytest.param(["--flat-rate-pence", "25", "--standing-charge-pence", "-1"], id="negative"),
    pytest.param(["--flat-rate-pence", "25", "--standing-charge-pence", "nan"], id="nan"),
])
def test_invalid_standing_charge(args):
    with pytest.raises(SystemExit) as exc:
        main.main(["--demo", *args])
    assert exc.value.code == 2


@pytest.mark.parametrize("extra, expected", [
    pytest.param([], "£0.00 (n/a)", id="units-only"),
    pytest.param(["--standing-charge-pence", "0"], "£0.45 (100.0%)", id="free-standing"),
])
def test_manual_zero_usage_comparison(extra, expected, capsys):
    from datetime import date
    from data import get_demo_consumption
    from periods import DateRange

    readings = get_demo_consumption(DateRange(date(2025, 1, 1), date(2025, 1, 2)))
    for record in readings:
        record["consumption"] = 0
    with patch.object(main, "get_demo_consumption", return_value=readings), patch.object(main.plt, "show"):
        main.main(["--demo", "--from", "2025-01-01", "--to", "2025-01-01",
                   "--flat-rate-pence", "30", *extra])
    output = capsys.readouterr().out
    assert expected in output
    assert ("Unit costs only" in output) == (not extra)


@pytest.mark.parametrize("count", [0, 1])
def test_failed_offer_lookups_are_visible_without_fallback(count, capsys):
    from dataclasses import replace

    catalogue = main.demo_catalogue()
    partial = replace(catalogue, offers=catalogue.offers[:count], failures=("FAILED",))
    with patch.object(main, "demo_catalogue", return_value=partial), patch.object(main.plt, "show"):
        main.main(["--demo", "--month", "2025-07"])
    output = capsys.readouterr().out
    assert "Incomplete ranking. Failed lookups: FAILED" in output
    assert ("No matching fixed offers" in output) == (count == 0)
    assert len(main.plt.gcf().axes[2].patches) == 31 * count
