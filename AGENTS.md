# Repository Guidelines

## Project Structure & Module Organization

Application code lives in `src/`: `data.py` fetches Octopus Energy readings, `consumption.py` validates readings and calculates tariff costs, and `main.py` provides the command-line entry point and Matplotlib report. Matching pytest modules live in `tests/` (`test_data.py`, `test_consumption.py`, and `test_main.py`). Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. There is no separate assets directory.

## Build, Test, and Development Commands

- `uv sync --locked` installs the pinned dependencies into `.venv`.
- `uv run src/main.py --demo` displays a sample report without API credentials.
- `uv run --env-file .env src/main.py` fetches real readings and displays the report.
- `uv run pytest` runs the full test suite.

This is a script project; it has no separate build step. Use `--flat-rate-pence 30.00` with either run command to change the comparison rate.

## Coding Style & Naming Conventions

Use Python 3.10 or newer, four-space indentation, and standard `snake_case` names for modules, functions, and variables. Keep network requests in `data.py`, pricing rules in `consumption.py`, and presentation in `main.py`; avoid work at import time. Name test files `test_*.py` and test functions `test_*`. No formatter or linter is configured, so keep changes consistent with nearby code and run `git diff --check` before committing.

## Testing Guidelines

Tests use pytest with fixtures and parametrized cases; `unittest.mock` remains available for mocking. Add focused tests for behavior changes, especially API pagination, malformed readings, tariff boundaries, and Europe/London clock changes. Mock API requests and chart display; tests should not require credentials or network access. Shared fixtures in `tests/conftest.py` block real HTTP requests, select the noninteractive Matplotlib backend, and close figures after each test. There is no numeric coverage target, but the full suite should pass before a pull request.

## Commit & Pull Request Guidelines

Recent commits use short, imperative subjects such as `Apply tariff rates using London local time`. Keep each commit focused. Pull requests should describe the behavior change, list the test command and result, and link a related issue when one exists. Include a chart screenshot when the visual report changes.

## Security & Configuration

Copy `.env.example` to `.env` for local credentials. Never commit API keys, MPANs, meter serial numbers, or real consumption data. `.env` is ignored by Git; use `--demo` when reviewing behavior without account access.
