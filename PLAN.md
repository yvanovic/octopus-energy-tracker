# Project improvement plan

## Goal and review process

Keep the Python CLI and Matplotlib report. Migrate tests to pytest, add monthly
and yearly consumption reports, and compare the current Cosy tariff against
published Octopus fixed offers using actual consumption and today's prices.

Implement the batches below in order. Pause after each batch with the diff and
validation results for user review; wait for feedback before starting the next.
Preserve existing uncommitted changes. Do not commit without a separate request.

## Batch 1: pytest migration

- Add pytest as a development dependency and update `uv.lock`.
- Configure test discovery and the `src` import path in `pyproject.toml`; remove
  per-test `sys.path` modifications.
- Convert existing unittest classes to pytest functions, assertions, fixtures,
  and parametrized cases. Retain `unittest.mock` where useful.
- Provide shared fixtures for synthetic readings and mocked API responses;
  run Matplotlib with a noninteractive backend and close figures after tests.
- Preserve existing coverage. Keep tests offline and independent of credentials.
- Update README and repository guidelines to use `uv run pytest`.

## Batch 2: date-range reporting

Keep the last seven complete London days as the default. Add mutually exclusive
selectors:

- `--month YYYY-MM`
- `--year YYYY`
- `--last-12-months`: previous twelve complete calendar months
- `--from YYYY-MM-DD --to YYYY-MM-DD`: inclusive user-facing dates

Convert London-midnight boundaries to UTC and use an exclusive end internally.
For a current month or year, stop at yesterday and label the period as partial;
reject wholly future periods. Apply the same completed-day limit to custom ranges.

Fetch half-hourly consumption before aggregation, preserving timezone-aware
interval boundaries. Report daily totals for ranges up to 31 days and monthly
totals for longer ranges. Extend offline demo data to all supported periods.

Detect missing half-hours, duplicates, and malformed intervals. Account for
46- and 50-interval clock-change days. Show observed usage and incomplete coverage,
but withhold full-period savings rankings when readings are missing. Never count
missing consumption as zero. Do not extrapolate a month into an annual estimate.

## Batch 3: account and tariff discovery

- Add `OCTOPUS_ACCOUNT_NUMBER` to `.env.example`. Use the existing API key and
  configured MPAN to identify the active import agreement, Cosy tariff code,
  and electricity region. Use monthly Direct Debit prices.
- Discover currently available Octopus domestic, non-prepayment, single-rate
  fixed electricity products for that region. Exclude restricted offers and
  unsupported pricing models.
- Fetch VAT-inclusive prices, standing charges, names, terms, and published exit
  fees. Follow pagination for all relevant endpoints.
- Resolve a current rate snapshot for the account's Cosy tariff, including its
  complete daily schedule in Europe/London time.
- Keep HTTP requests in `data.py` and pricing logic in `consumption.py`. Introduce
  explicit tariff and comparison-result types carrying rates, provenance, cost
  components, and coverage; replace ambiguous names such as `cost_new`.
- Fail clearly if the active Cosy tariff or its prices cannot be resolved. Never
  substitute hard-coded live prices. Report failed candidate lookups explicitly.

Reference: [Octopus API endpoints](https://developer.oegb-kraken.energy/guides/rest/api-endpoints/).

## Batch 4: switching savings and reports

Replay the selected historical usage against today's Cosy daily schedule and
fixed prices. These are switching scenarios, not reconstructed historical bills
or forecasts of future consumption or tariff changes.

- Cost = consumption charges + one standing charge per London calendar day.
- `switch_savings = cosy_total - fixed_total`: positive means switching costs less.
  Calculate percentage savings against the Cosy total, or `n/a` if it is zero.
- Rank valid fixed offers by total cost. Display tariff codes, unit prices,
  standing charges, terms, exit fees, and retrieval time. If candidate lookups
  failed, label the ranking as incomplete.
- Describe savings as energy-and-standing-charge savings before switching fees
  or incentives. Do not deduct a candidate's exit fee as an upfront switching cost.
- Print a ranked table; chart actual kWh, Cosy versus the cheapest valid fixed
  offer, and switching savings at the selected daily/monthly granularity.
- Retain `--flat-rate-pence` as an explicit manual comparison mode; add a manual
  standing-charge option. If omitted, label the comparison as unit-cost-only.
- Use clearly labelled synthetic tariffs in offline demo mode.

## Validation and acceptance

Run `uv run pytest` and `git diff --check` for each batch. Cover:

- Existing validation, pagination, CLI failures, and demo behavior.
- Account/MPAN matching, active agreements, region and payment-method selection,
  tariff filtering, unavailable tariffs, and partial API failures.
- VAT-inclusive prices, standing charges, positive/negative savings, ties, and
  zero consumption.
- Cosy tariff boundaries, both clock changes, leap years, month/year boundaries,
  missing readings, and duplicate intervals.
- Monthly totals reconciling with yearly totals and charts matching summaries.

Visually inspect monthly and yearly demo reports when presentation changes, and
include screenshots with the PR. Keep automated tests offline.

## Defaults and scope

Use actual consumption history, today's tariff prices, monthly Direct Debit,
account-based tariff identification, and discovery of available fixed plans.
Limit this version to the configured electricity import meter, CLI, and
Matplotlib. Gas, automatic switching, a web application, historical bill
reconstruction, and annual extrapolation are out of scope.
