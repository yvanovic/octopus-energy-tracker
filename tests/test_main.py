import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import main


class CommandLineTests(unittest.TestCase):
    def test_demo_does_not_load_credentials_or_call_api(self):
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

    def test_custom_flat_rate_reaches_calculation_and_chart(self):
        with (
            patch.object(main, "get_demo_consumption", return_value=[{"consumption": 1}]),
            patch.object(main, "process_consumption_data", return_value="processed") as process,
            patch.object(main, "render_report") as render,
        ):
            main.main(["--demo", "--flat-rate-pence", "30.5"])
        process.assert_called_once_with([{"consumption": 1}], flat_rate=30.5)
        render.assert_called_once_with("processed", demo=True, flat_rate=30.5)

    def test_nonpositive_flat_rate_is_rejected(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exit_context:
            main.main(["--demo", "--flat-rate-pence", "0"])
        self.assertEqual(exit_context.exception.code, 2)

    def test_missing_credentials_exits_without_demo_fallback(self):
        with (
            patch.object(main, "load_credentials", side_effect=ValueError("Missing credentials")),
            patch.object(main, "get_demo_consumption") as demo,
            patch.object(main, "render_report") as render,
        ):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exit_context:
                main.main([])
        self.assertEqual(exit_context.exception.code, 1)
        demo.assert_not_called()
        render.assert_not_called()

    def test_malformed_readings_exit_without_rendering(self):
        with (
            patch.object(main, "get_demo_consumption", return_value=[{"bad": "record"}]),
            patch.object(main, "render_report") as render,
            contextlib.redirect_stderr(io.StringIO()) as errors,
            self.assertRaises(SystemExit) as exit_context,
        ):
            main.main(["--demo"])
        self.assertEqual(exit_context.exception.code, 1)
        self.assertIn("interval_start", errors.getvalue())
        render.assert_not_called()

    def test_zero_consumption_report_uses_actual_date_span(self):
        records = [
            {"interval_start": "2026-12-01T00:00:00Z", "consumption": 0},
            {"interval_start": "2026-12-03T00:00:00Z", "consumption": 0},
        ]
        daily_data = main.process_consumption_data(records)
        with (
            patch.object(main.plt, "show"),
            contextlib.redirect_stdout(io.StringIO()) as output,
        ):
            main.render_report(daily_data)
        title = main.plt.gcf()._suptitle.get_text()
        main.plt.close("all")
        self.assertIn("2026-12-01 to 2026-12-03", title)
        self.assertIn("Days with Readings:    2", output.getvalue())
        self.assertIn("£0.00 (n/a)", output.getvalue())

    def test_empty_report_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "No consumption data"):
            main.render_report(pd.DataFrame())


if __name__ == "__main__":
    unittest.main()
