# Repository Guidelines

## Project Structure & Module Organization

Application code lives in `src/`: `data.py` fetches readings and prices, `reading_cache.py` stores complete days locally, `tariffs.py` validates agreements and schedules, `consumption.py` validates readings and calculates tariff costs, `periods.py` resolves London calendar ranges, and `main.py` provides the command-line entry point and Matplotlib report. Matching pytest modules live in `tests/` (`test_data.py`, `test_consumption.py`, `test_periods.py`, `test_reading_cache.py`, `test_tariffs.py`, and `test_main.py`). Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. There is no separate assets directory.

## Build, Test, and Development Commands

- `uv sync --locked` installs the pinned dependencies into `.venv`.
- `uv run src/main.py --demo` displays a sample report without API credentials.
- `uv run --env-file .env src/main.py` fetches real readings and displays the report.
- `uv run pytest` runs the full test suite.

This is a script project; it has no separate build step. Default reports rank fixed offers by cost. Use `--flat-rate-pence 30.00` for a manual energy-only comparison or add `--standing-charge-pence 42` to include both standing charges. Positive savings mean switching costs less.

## Coding Style & Naming Conventions

Use Python 3.10 or newer, four-space indentation, and standard `snake_case` names for modules, functions, and variables. Keep network requests in `data.py`, pricing rules in `consumption.py`, and presentation in `main.py`; avoid work at import time. Name test files `test_*.py` and test functions `test_*`. No formatter or linter is configured, so keep changes consistent with nearby code and run `git diff --check` before committing.

## Testing Guidelines

Tests use pytest functions with plain `assert` statements. Use `pytest.raises` for expected errors, `pytest.approx` with an explicit tolerance for calculated costs, and `@pytest.mark.parametrize` with descriptive case IDs for related inputs. Use `capsys` to check CLI output and `unittest.mock` or `monkeypatch` to replace dependencies.

- Reuse the `reading` fixture for synthetic half-hourly readings with valid interval boundaries and `api_response` for mocked JSON responses. Construct malformed records directly when testing validation.
- Shared setup in `tests/conftest.py` selects Matplotlib's noninteractive `Agg` backend. Autouse fixtures close figures after every test and fail on unmocked Requests HTTP calls. Mock API requests and `plt.show`; tests must not depend on credentials, real consumption data, or network access.
- Test discovery (`tests/`) and the import path (`src/`) are configured in `pyproject.toml`; do not add per-test `sys.path` modifications.
- Add focused tests for behavior changes, especially API pagination, malformed readings, tariff boundaries, Europe/London clock changes, CLI errors, and offline demo behavior. Use explicit dates to keep time-sensitive tests deterministic.
- Run `uv run pytest` for the full suite, or `uv run pytest tests/test_data.py` for a focused module. Use `uv run --locked pytest` to validate against the committed lockfile. There is no numeric coverage target, but the full suite should pass before a pull request.

## Commit & Pull Request Guidelines

Recent commits use short, imperative subjects such as `Apply tariff rates using London local time`. Keep each commit focused. Pull requests should describe the behavior change, list the test command and result, and link a related issue when one exists. Include a chart screenshot when the visual report changes.

## Security & Configuration

Copy `.env.example` to `.env` for local credentials. Use a temporary cache directory in tests. Never commit `.octopus-cache/`, API keys, MPANs, meter serial numbers, or real consumption data. `.env` is ignored by Git; use `--demo` when reviewing behavior without account access.
