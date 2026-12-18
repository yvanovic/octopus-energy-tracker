# Octopus Energy Tracker

📊 A Python tool to fetch and visualize daily electricity consumption and estimated switching savings from **Octopus Energy**, with tariff and savings breakdowns.

Explore actual consumption over time and compare estimated switching savings using the configured tariff rates.

## Features

✨ **Visualizations:**
- 3-panel report with daily or monthly consumption, cost comparison, and savings
- Side-by-side comparison of Cosy and the cheapest matching fixed offer
- Color-coded bars for daily savings and additional costs

🔒 **Security:**
- API credentials stored in environment variables (`.env`)
- `.env` excluded via `.gitignore`

📊 **Analytics:**
- Weekly, monthly, yearly, and custom-date reports with consumption coverage
- Tariff period analysis (see which times cost you most)
- Regional fixed offers ranked by total cost
- Explicit demo mode for trying the report without API credentials

## Quick Start

1. **Clone the repository:**

   ```bash
   git clone https://github.com/yvanovic/octopus-energy-tracker.git
   cd octopus-energy-tracker
   ```

2. **Install dependencies with [uv](https://docs.astral.sh/uv/getting-started/installation/):**

   ```bash
   uv sync
   ```

3. **Configure credentials:**
   - Copy `.env.example` to `.env`
   - Edit `.env` and add your Octopus Energy credentials (get these from your [account settings](https://octopus.energy/dashboard/developer/)):
     - `OCTOPUS_API_KEY`: Your API key
     - `OCTOPUS_ACCOUNT_NUMBER`: The A- account number shown on your bill
     - `OCTOPUS_MPAN`: Your meter point identification number
     - `OCTOPUS_SERIAL_METER`: Your meter serial number

   ```bash
   cp .env.example .env
   # Edit .env with your actual credentials
   ```

4. **Run the script:**

   ```bash
   uv run --env-file .env src/main.py
   ```

   To use sample readings instead, run `uv run src/main.py --demo`.
   To compare against a different flat rate, add `--flat-rate-pence 30.00` (pence per kWh).

### Inspect live tariffs

Add `OCTOPUS_ACCOUNT_NUMBER` to your local `.env` alongside your existing credentials.
Run `uv run --env-file .env src/main.py --list-tariffs` to see the active Cosy
schedule and published fixed offers for the same electricity region. This command
skips consumption downloads. It uses VAT-inclusive monthly Direct Debit prices.
It excludes export, restricted, prepayment, Zero Bills and time-of-use offers.
Failed lookups are listed separately. Published prices do not confirm eligibility.

### Compare switching costs

Run `uv run --env-file .env src/main.py --last-12-months` to compare the
previous twelve complete calendar months using today's regional prices.
The same date selectors work with synthetic readings and tariffs in `--demo`.

The report prices each historical half-hour at the current London Cosy rate
and compares the result with each published single-rate offer. Both sides add
one standing charge per selected London day, including clock-change days.
Offers are sorted by total cost, with ties resolved by tariff code. The chart
uses the cheapest fixed offer over the entire range, even when another offer
would be cheaper for one month. A failed candidate lookup marks the ranking
incomplete. If no offers match, the report still shows usage and Cosy costs.

For a manual quote, supply VAT-inclusive prices in pence. For example,

```bash
uv run src/main.py --demo --flat-rate-pence 29.5 --standing-charge-pence 42
```

An explicit zero means the quoted tariff has no standing charge. Omit
`--standing-charge-pence` to exclude standing charges on **both** sides.
Manual mode skips fixed-offer discovery. Live reports always require an active
Cosy agreement and its current prices.

### Download progress and local cache

Live reports request up to 1,500 half-hour readings per page and show progress
on stderr. A typical year needs about 12 consumption pages on the first run.
The progress count includes any boundary overlaps returned by the API. The final
coverage count uses validated, unique readings inside the selected dates.

The app saves only complete London days under `.octopus-cache/` in this checkout.
Each meter gets a separate directory keyed by a hash of its MPAN and serial.
The files contain private, unencrypted kWh values in half-hour order. Git ignores
this directory. No API key, account number or tariff price is stored there.
Keep the directory private and delete it to clear all cached readings.

Overlapping reports download only the missing ranges. Incomplete days are
retried on the next run. Complete days stay cached until refreshed or deleted.
Current tariffs are fetched on every live run. Demo mode bypasses the cache.

```bash
# Re-fetch corrected readings for the selected month and replace its cached days
uv run --env-file .env src/main.py --month 2026-11 --refresh-cache

# Bypass the cache entirely for this run
uv run --env-file .env src/main.py --last-12-months --no-cache
```

### Select a reporting period

The default is the previous seven complete Europe/London days. Choose one period:

```bash
uv run src/main.py --demo --month 2026-11
uv run src/main.py --demo --year 2025
uv run src/main.py --demo --last-12-months
uv run src/main.py --demo --from 2026-10-01 --to 2026-11-30
```

For real readings, replace `--demo` with `--env-file .env` before `src/main.py`.
`--from` and `--to` must be supplied together and include both boundary dates.
`--last-12-months` selects the previous twelve complete calendar months.
Demo usage is synthetic and repeatable by date, with daily variation, higher
weekend usage, and an illustrative winter peak. It is not your meter data or a
forecast. Overlapping demo ranges use identical readings for the same dates.

Current months/years and custom ranges extending into today or the future stop
at yesterday and are labelled **PARTIAL PERIOD**. Ranges with no completed days
are rejected. Reports show daily totals for up to 31 selected days and monthly
totals for longer ranges. A short period is never extrapolated into a year.

### IDE Debugging

**PyCharm:**
1. Open `Run` → `Edit Configurations...`
2. Select your Python configuration (or create a new one)
3. Under `Environment variables`, add:
   ```
   OCTOPUS_ACCOUNT_NUMBER=A-XXXXXXXX;OCTOPUS_API_KEY=your_api_key;OCTOPUS_MPAN=your_mpan;OCTOPUS_SERIAL_METER=your_serial_meter
   ```
   (Use `;` as separator on Windows, `:` on macOS/Linux)
4. Click `Apply` and debug normally

**VS Code:**
1. Add to `.vscode/launch.json`:
   ```json
   {
     "version": "0.2.0",
     "configurations": [
       {
         "name": "Python: Main",
         "type": "python",
         "request": "launch",
         "program": "${workspaceFolder}/src/main.py",
         "console": "integratedTerminal",
         "env": {
           "OCTOPUS_ACCOUNT_NUMBER": "A-XXXXXXXX",
           "OCTOPUS_API_KEY": "your_api_key",
           "OCTOPUS_MPAN": "your_mpan",
           "OCTOPUS_SERIAL_METER": "your_serial_meter"
         }
       }
     ]
   }
   ```
2. Run with `F5` or `Run → Start Debugging`

**Command Line:**
```bash
uv run --env-file .env src/main.py
```

**Note:** `.env` is in `.gitignore`; keep credentials out of other tracked files.

## Output

The script displays:

- **3-panel visualization** with daily or monthly consumption, cost comparison, and savings
- **Summary statistics**: Selected date span, days with readings, half-hour coverage, consumption, estimated costs, and savings
- **Daily/monthly breakdown**: Observed consumption, comparison costs, and interval coverage
- **Tariff period breakdown**: Observed costs by time-of-use period

**Positive savings mean switching costs less.** Savings equal the Cosy cost
minus the fixed cost. The percentage uses Cosy as the baseline and displays
`n/a` when that baseline is zero. Exit fees and incentives are excluded.
The comparison assumes unchanged usage and prices for the selected dates.
It estimates a switching scenario and cannot reconstruct historical bills or
predict prices after a fixed term ends.

Missing days/months remain visible as `missing`. An asterisk marks incomplete
periods in charts. The report shows observed kWh but withholds costs and savings
for incomplete periods, along with the overall ranking, savings and daily average.
Complete days or months still show comparisons using the first valid offer by
tariff code as a consistent reference. Zero consumption with full coverage counts
as a complete period and incurs any applicable standing charge.
Coverage expects 46 half-hours on the spring clock-change day and 50 in autumn.

## Project Structure

```
octopus-energy-tracker/
├── src/
│   ├── main.py          # Visualization and reporting
│   ├── data.py          # API data fetching
│   ├── consumption.py   # Data validation, aggregation, and tariff calculations
│   ├── tariffs.py       # Agreement matching and tariff snapshots
│   └── periods.py       # London calendar ranges and date selection
├── pyproject.toml       # Project metadata and dependencies
├── uv.lock              # Locked dependency versions
├── tests/               # Data fetching, pricing, and command-line tests
├── .env.example         # Environment variables template
├── .gitignore           # Git ignore rules
└── README.md            # This file
```

## How It Works

1. **`periods.py`**: Resolves date selectors into complete London days and UTC boundaries
2. **`data.py`**: Fetches all pages of half-hourly consumption using the API's default newest-first order; processing sorts readings chronologically
3. **`consumption.py`**: Validates intervals, trims API boundary overlap, applies configured local-hour prices, and aggregates with coverage counts
4. **`main.py`**: Prints the breakdown and generates daily or monthly visualizations

The script reports API errors instead of substituting sample readings. Use `--demo` to display clearly labelled sample data.
Identical repeated intervals are counted once and the report shows how many repeats were removed. Conflicting readings for the same interval, malformed records, non-half-hour intervals, and invalid consumption produce an error. Gaps produce an explicitly incomplete report of observed consumption; an entirely empty range produces an error.

Run the automated tests with `uv run pytest`.

## Demo Tariff Rates

| Period | Time | Rate |
|--------|------|------|
| Off-peak (night) | 00:00 - 04:00 | 28.80p/kWh |
| Shoulder | 04:00 - 07:00 | 14.12p/kWh |
| Mid-peak | 07:00 - 13:00 | 28.80p/kWh |
| Shoulder | 13:00 - 16:00 | 14.12p/kWh |
| Peak (evening) | 16:00 - 19:00 | 43.19p/kWh |
| Off-peak (evening) | 19:00 - 22:00 | 28.80p/kWh |
| Shoulder | 22:00 - 00:00 | 14.12p/kWh |

These are London local times. Live reports obtain current Cosy prices from Octopus. Demo offers and standing charges are synthetic.

## Troubleshooting

**"Missing Octopus credentials"**
- Make sure you've created `.env` file and added all four account settings
- Check the variable names against `.env.example` without printing credentials.

**"No consumption data available"**
- Check that your meter has readings for the selected dates
- Use `uv run src/main.py --demo` to view the report with sample readings
- Check your API key is valid on [Octopus Dashboard](https://octopus.energy/dashboard/developer/)

**"Consumption records must include ..." or "Consumption must be ..."**
- The API returned an incomplete or invalid reading; check the meter data before relying on the report

**IdealIDE debugging not working**
- Ensure environment variables are set in your IDE's run configuration
- Test from command line first: `uv run --env-file .env src/main.py`

## Contributing

Contributions are welcome! Feel free to:
- Report bugs as GitHub issues
- Suggest new features
- Submit pull requests with improvements

## License

MIT License - feel free to use this project however you like.

## Disclaimer

This is an unofficial tool not affiliated with Octopus Energy. Use at your own discretion.
