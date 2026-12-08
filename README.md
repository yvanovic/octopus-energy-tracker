# Octopus Energy Tracker

📊 A Python tool to fetch and visualize daily electricity consumption and estimated unit costs from **Octopus Energy**, with tariff and savings breakdowns.

Track your spending across different tariff periods and see exactly how much you're saving with dynamic time-of-use pricing.

## Features

✨ **Visualizations:**
- 3-panel weekly dashboard with daily consumption, cost comparison, and savings
- Side-by-side comparison of Octopus vs flat-rate pricing
- Color-coded bars for daily savings and additional costs

🔒 **Security:**
- API credentials stored in environment variables (`.env`)
- `.env` excluded via `.gitignore`

📊 **Analytics:**
- Weekly consumption summary and daily breakdown
- Tariff period analysis (see which times cost you most)
- Savings calculation vs flat-rate comparison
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

### IDE Debugging

**PyCharm:**
1. Open `Run` → `Edit Configurations...`
2. Select your Python configuration (or create a new one)
3. Under `Environment variables`, add:
   ```
   OCTOPUS_API_KEY=your_api_key;OCTOPUS_MPAN=your_mpan;OCTOPUS_SERIAL_METER=your_serial_meter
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

- **3-panel weekly visualization** with daily consumption, cost comparison, and savings
- **Summary statistics**: Actual date span, days with readings, consumption, estimated costs, and savings
- **Daily breakdown**: Consumption and costs for each day
- **Period breakdown**: Costs by tariff period across the week

Only unit consumption costs are calculated. Standing charges and other bill items are not included. A day without readings is omitted from the daily breakdown; the average uses days with readings. If the comparison cost is zero, percentage savings display as `n/a`.

## Project Structure

```
octopus-energy-tracker/
├── src/
│   ├── main.py          # Visualization and reporting
│   ├── data.py          # API data fetching
│   └── consumption.py   # Data processing and tariff calculations
├── pyproject.toml       # Project metadata and dependencies
├── uv.lock              # Locked dependency versions
├── tests/               # Data fetching, pricing, and command-line tests
├── .env.example         # Environment variables template
├── .gitignore           # Git ignore rules
└── README.md            # This file
```

## How It Works

1. **`data.py`**: Fetches all pages of hourly consumption for the previous seven complete Europe/London days
2. **`consumption.py`**: Converts readings to Europe/London time and applies tariff rates by local hour
3. **`main.py`**: Generates visualizations and calculates savings

The script reports API errors instead of substituting sample readings. Use `--demo` to display clearly labelled sample data.
Invalid or incomplete readings produce an error instead of a partial cost report.

Run the automated tests with `uv run python -m unittest discover -s tests`.

## Tariff Rates (Current)

| Period | Time | Rate |
|--------|------|------|
| Off-peak (night) | 00:00 - 04:00 | 28.80p/kWh |
| Shoulder | 04:00 - 07:00 | 14.12p/kWh |
| Mid-peak | 07:00 - 13:00 | 28.80p/kWh |
| Shoulder | 13:00 - 16:00 | 14.12p/kWh |
| Peak (evening) | 16:00 - 19:00 | 43.19p/kWh |
| Off-peak (evening) | 19:00 - 22:00 | 28.80p/kWh |
| Shoulder | 22:00 - 00:00 | 14.12p/kWh |

These are London local times. Update the rates in `src/consumption.py` if your tariff changes. The flat-rate comparison defaults to 28.43p/kWh and can be overridden with `--flat-rate-pence`.

## Troubleshooting

**"Missing Octopus credentials"**
- Make sure you've created `.env` file and added all three credentials
- Check that environment variables are correctly set: `echo $OCTOPUS_API_KEY`

**"No consumption data available"**
- Check that your meter has readings for the previous seven complete days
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
