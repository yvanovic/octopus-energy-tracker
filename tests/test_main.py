import sys
import unittest
from pathlib import Path
from unittest.mock import patch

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
        render.assert_called_once_with("processed", demo=True)

    def test_missing_credentials_exits_without_demo_fallback(self):
        with (
            patch.object(main, "load_credentials", side_effect=ValueError("Missing credentials")),
            patch.object(main, "get_demo_consumption") as demo,
            patch.object(main, "render_report") as render,
        ):
            with self.assertRaises(SystemExit) as exit_context:
                main.main([])
        self.assertEqual(exit_context.exception.code, 1)
        demo.assert_not_called()
        render.assert_not_called()


if __name__ == "__main__":
    unittest.main()
