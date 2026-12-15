from unittest.mock import patch

import pandas as pd
import pytest

import main


def test_demo_does_not_load_credentials_or_call_api():
    with (
        patch.object(main, "load_credentials") as credentials,
        patch.object(main, "get_last_week_consumption") as fetch,
        patch.object(main, "get_demo_consumption", return_value=[{"consumption": 1}]),
        patch.object(main, "process_consumption_data", return_value="processed"),
        patch.object(main, "render_report") as render,
    ):
        main.main(["--demo"])
    credentials.assert_not_called()
    fetch.assert_not_called()
    render.assert_called_once_with("processed", demo=True, flat_rate=main.FLAT_RATE)


def test_custom_flat_rate_reaches_calculation_and_chart():
    with (
        patch.object(main, "get_demo_consumption", return_value=[{"consumption": 1}]),
        patch.object(main, "process_consumption_data", return_value="processed") as process,
        patch.object(main, "render_report") as render,
    ):
        main.main(["--demo", "--flat-rate-pence", "30.5"])
    process.assert_called_once_with([{"consumption": 1}], flat_rate=30.5)
    render.assert_called_once_with("processed", demo=True, flat_rate=30.5)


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
        main.render_report(daily_data)
    title = main.plt.gcf()._suptitle.get_text()
    output = capsys.readouterr().out
    assert "2026-12-01 to 2026-12-03" in title
    assert "Days with Readings:    2" in output
    assert "£0.00 (n/a)" in output


def test_empty_report_is_rejected():
    with pytest.raises(ValueError, match="No consumption data"):
        main.render_report(pd.DataFrame())
