import argparse
import math
import sys

import matplotlib.pyplot as plt
import requests

from consumption import compare_offers, demo_catalogue, process_consumption_data, summarize_consumption
from tariffs import Catalogue, Tariff
from data import discover_tariffs, get_consumption, get_demo_consumption, load_credentials
from periods import select_date_range
from reading_cache import ReadingCache


def positive_flat_rate(value):
    """Parse a positive comparison rate in pence per kWh."""
    try:
        rate = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("flat rate must be a number") from exc
    if not math.isfinite(rate) or rate <= 0:
        raise argparse.ArgumentTypeError("flat rate must be greater than zero")
    return rate


def standing_charge(value):
    charge = float(value)
    if not math.isfinite(charge) or charge < 0:
        raise argparse.ArgumentTypeError("standing charge must be finite and nonnegative")
    return charge


def print_comparisons(ranking, catalogue, unit_only, manual):
    if catalogue.failures:
        print("Incomplete ranking. Failed lookups: " + ", ".join(catalogue.failures))
    if not ranking:
        return
    print("Manual comparison" if manual else "Fixed offers by total cost (lowest first)")
    print(f"{'Tariff':<32} {'Energy':>10} {'Standing':>10} {'Total':>10} {'Switch savings':>19}")
    for result in ranking:
        offer = result.offer
        percent = f"{result.percent:.1f}%" if result.percent is not None else "n/a"
        standing = "excluded" if unit_only else f"£{result.standing:.2f}"
        savings = f"£{result.savings:.2f} ({percent})"
        print(f"{offer.code:<32} £{result.energy:>9.2f} {standing:>10} £{result.total:>9.2f} {savings:>19}")
        details = f"  {offer.name} | {offer.rates[0]:.4f}p/kWh"
        if not unit_only:
            details += f" | {offer.standing_pence:.4f}p/day"
        if not manual:
            fee = "unpublished" if offer.exit_fee_pence is None else f"£{offer.exit_fee_pence / 100:.2f}"
            details += f" | {offer.term_months} months | exit fee {fee}"
        print(details)


def render_report(daily_data, catalogue, demo=False, date_range=None, *, unit_only=False, manual=False):
    summary, date_range = summarize_consumption(daily_data, date_range)
    summary, ranking, reference = compare_offers(summary, catalogue, unit_only=unit_only)
    complete = bool(summary["complete"].all())
    basis = "Unit costs only" if unit_only else "Energy and standing charges"
    label = reference.name if reference else "No fixed offer"
    frequency = date_range.granularity.capitalize()
    labels = summary.index.tolist()
    status = " — PARTIAL PERIOD (through yesterday)" if date_range.partial else ""
    if not complete:
        status += " — INCOMPLETE READINGS"
    if catalogue.failures:
        status += " — INCOMPLETE CATALOGUE"
    if demo:
        status += " — DEMO DATA"

    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    fig.suptitle(f"{date_range.label}{status}\nCosy vs {label}  |  {basis}",
                 fontsize=13, fontweight="bold")
    x = list(range(len(summary)))
    axes[0].bar(x, summary["consumption"], color="#3498db")
    axes[0].set_title(f"{frequency} Consumption (observed)")
    axes[0].set_ylabel("Consumption (kWh)")
    width = 0.38
    positions = [i for i, full in enumerate(summary["complete"]) if full]
    periods = summary.loc[summary["complete"]]
    if positions:
        axes[1].bar([i - width / 2 for i in positions], periods["cosy_total"], width,
                    label="Cosy", color="#4477aa")
        if reference:
            axes[1].bar([i + width / 2 for i in positions], periods["fixed_total"], width,
                        label=label, color="#eeaa55")
        axes[1].margins(y=0.18)
        axes[1].legend(loc="upper center", ncol=2, fontsize=9)
    axes[1].set_title(f"{frequency} costs (£)")
    axes[2].set_title(f"{frequency} savings from switching (£)")
    if positions and reference:
        axes[2].bar(positions, periods["savings"], color=[
            "#15876b" if value >= 0 else "#c64945" for value in periods["savings"]
        ])
        axes[2].axhline(0, color="black", linewidth=0.8)
    else:
        reason = "No matching fixed offers" if not reference else "Incomplete consumption coverage"
        axes[2].text(0.5, 0.5, reason, ha="center", transform=axes[2].transAxes)
    # Mark incomplete buckets, including wholly absent days/months.
    tick_labels = [label + (" *" if not full else "")
                   for label, full in zip(labels, summary["complete"])]
    for ax in axes:
        ax.set_xlim(-0.6, len(x) - 0.4)
        ax.set_xticks(x)
        ax.set_xticklabels(tick_labels, rotation=60, ha="right", fontsize=8)
        ax.set_xlabel("Date" if date_range.granularity == "daily" else "Month")
        ax.grid(axis="y", alpha=0.3)
    footnote = "Positive savings mean switching costs less. Exit fees and incentives excluded."
    if not complete:
        footnote += "  * Incomplete readings. No full-period ranking."
    fig.text(0.5, 0.02, footnote, ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))

    total_consumption = daily_data["consumption"].sum()
    received, expected = int(summary["received"].sum()), int(summary["expected"].sum())
    print(f"\nENERGY SUMMARY ({date_range.label}){status}")
    print(f"Consumption (observed): {total_consumption:.2f} kWh")
    print(f"Days with Readings:    {daily_data['date'].nunique()} / {date_range.days}")
    print(f"Half-hour coverage:    {received}/{expected} ({received/expected:.1%})")
    duplicates_removed = daily_data.attrs.get("duplicates_removed", 0)
    if duplicates_removed:
        print(f"Identical duplicate readings removed: {duplicates_removed}")
    if complete:
        print(f"Average per Day:       {total_consumption/date_range.days:.2f} kWh")
    cosy = catalogue.cosy
    print(f"{basis} at current prices, before exit fees or incentives. Positive means switching saves money.")
    print(f"{cosy.name} ({cosy.code}) | {cosy.as_of.isoformat(timespec='seconds')} | "
          + " / ".join(f"{rate:.4f}" for rate in sorted(set(cosy.rates))) + "p/kWh")
    if not unit_only:
        print(f"Cosy standing charge: {cosy.standing_pence:.4f}p/day")
    if complete:
        print(f"Cosy total: £{summary['cosy_total'].sum():.2f}")
    else:
        print("Savings unavailable for the full period: incomplete consumption coverage; missing usage is not zero.")
        print("No ranking. Costs and savings shown only for complete periods.")
    print_comparisons(ranking, catalogue, unit_only, manual)
    if reference:
        print(f"Breakdown comparison: {label} ({reference.code}), {reference.rates[0]:.4f}p/kWh")
        if not complete and not manual:
            print("Reference chosen by tariff code, without ranking.")
    else:
        print("No matching fixed offers found. Switching savings unavailable.")
    print(f"\n{frequency.upper()} BREAKDOWN:")
    print(f"{'Period':<12} {'kWh':>10} {'Cosy (£)':>12} {'Fixed (£)':>12} {'Savings (£)':>12} {'Coverage':>14}")
    for label, row in summary.iterrows():
        values = [f"{row['consumption']:.2f}" if row["received"] else "missing"]
        values.extend(f"{row[key]:.2f}" if row["complete"] else "n/a"
                      for key in ("cosy_total", "fixed_total"))
        if not reference:
            values[2] = "n/a"
        saving = f"{row['savings']:.2f}" if row["complete"] and reference else "n/a"
        coverage = f"{int(row['received'])}/{int(row['expected'])}"
        print(f"{label:<12} {values[0]:>10} {values[1]:>12} {values[2]:>12} {saving:>12} {coverage:>14}")
    print("\nCOSY ENERGY ONLY (observed readings):")
    for period, rows in daily_data.groupby("period", sort=False):
        print(f"{period:25} | {rows['consumption'].sum():7.2f} kWh | "
              f"£{rows['cost_cosy'].sum():7.2f}")
    print("\nVisualization displayed. Close the window to exit.")
    plt.show(block=True)


def print_tariffs(catalogue):
    cosy = catalogue.cosy
    print(f"Monthly Direct Debit, VAT included as of {cosy.as_of.isoformat(timespec='seconds')}")
    print(f"Current tariff: {cosy.name} ({cosy.code}), {cosy.standing_pence:.4f}p/day")
    print("London time, rates in p/kWh")
    for slot, rate in enumerate(cosy.rates):
        if slot == 0 or rate != cosy.rates[slot - 1]:
            print(f"  From {slot // 2:02d}:{slot % 2 * 30:02d}  {rate:.4f}")
    print("Published single-rate fixed offers")
    for offer in catalogue.offers:
        fee = "unpublished" if offer.exit_fee_pence is None else f"£{offer.exit_fee_pence / 100:.2f}"
        print(f"{offer.name} ({offer.code}) | {offer.term_months} months | "
              f"{offer.rates[0]:.4f}p/kWh | {offer.standing_pence:.4f}p/day | exit fee {fee}")
    if not catalogue.offers:
        print("No matching offers found.")
    if catalogue.failures:
        print("Incomplete catalogue. Failed lookups: " + ", ".join(catalogue.failures))


def progress(message):
    print(message, file=sys.stderr, flush=True)


def download_progress(page, received, count):
    total = f"/{count:,}" if isinstance(count, int) else ""
    progress(f"  Page {page} · {received:,}{total} readings downloaded")


def load_live_readings(selected, credentials, catalogue, *, refresh=False, no_cache=False):
    cache = None if no_cache else ReadingCache(*credentials[1:])
    records, gaps = [], [selected]
    if cache and not refresh:
        records, gaps = cache.load(selected)
        hits = selected.days - sum(gap.days for gap in gaps)
        progress(f"Reading cache · {hits}/{selected.days} days available")
    for i, gap in enumerate(gaps, 1):
        progress(f"Downloading {gap.label} ({i}/{len(gaps)} ranges)")
        records.extend(get_consumption(gap, credentials, progress=download_progress))
    progress("Checking half-hour coverage and calculating costs…")
    rows = process_consumption_data(records, flat_rate=None, date_range=selected, cosy=catalogue.cosy)
    if cache and gaps:
        try:
            cache.save(rows, gaps)
        except OSError:
            progress("Could not update the local cache. Continuing with downloaded readings.")
    return rows


def main(argv=None):
    """Load credentials, fetch readings, calculate costs, and present the report."""
    parser = argparse.ArgumentParser(description="Show electricity consumption for complete London days (default: last seven days).")
    parser.add_argument("--list-tariffs", action="store_true",
                        help="Show current Cosy and regional fixed prices without fetching readings")
    parser.add_argument("--demo", action="store_true", help="Use sample readings without API credentials")
    parser.add_argument(
        "--flat-rate-pence",
        type=positive_flat_rate,

        metavar="PENCE",
        help="Compare only this manual rate in pence per kWh",
    )
    parser.add_argument("--standing-charge-pence", type=standing_charge, metavar="PENCE",
                        help="Manual fixed standing charge per day. Omit to compare energy only.")
    cache_options = parser.add_mutually_exclusive_group()
    cache_options.add_argument("--refresh-cache", action="store_true",
                               help="Download the selected dates again and update cached days")
    cache_options.add_argument("--no-cache", action="store_true",
                               help="Skip reading and writing the local consumption cache")
    selectors = parser.add_mutually_exclusive_group()
    selectors.add_argument("--month", metavar="YYYY-MM", help="Report a calendar month")
    selectors.add_argument("--year", metavar="YYYY", help="Report a calendar year")
    selectors.add_argument("--last-12-months", action="store_true",
                           help="Report the previous twelve complete calendar months")
    selectors.add_argument("--from", dest="start", metavar="YYYY-MM-DD",
                           help="First date, inclusive; requires --to")
    parser.add_argument("--to", dest="end", metavar="YYYY-MM-DD", help="Last date, inclusive")
    args = parser.parse_args(argv)
    try:
        date_range = select_date_range(month=args.month, year=args.year,
                                      last_12_months=args.last_12_months,
                                      start=args.start, end=args.end)
    except ValueError as exc:
        parser.error(str(exc))

    manual = args.flat_rate_pence is not None
    if not manual and args.standing_charge_pence is not None:
        parser.error("--standing-charge-pence requires --flat-rate-pence")
    if args.list_tariffs and (args.demo or manual):
        parser.error("--list-tariffs requires a live account without manual prices")
    try:
        if args.demo:
            catalogue = demo_catalogue()
            daily_data = process_consumption_data(
                get_demo_consumption(date_range), flat_rate=None, date_range=date_range, cosy=catalogue.cosy,
            )
        else:
            credentials = load_credentials()
            progress("Fetching current Cosy prices…" if manual else "Fetching Cosy and regional fixed prices…")
            catalogue = discover_tariffs(credentials, include_offers=not manual)
            if args.list_tariffs:
                print_tariffs(catalogue)
                return
            daily_data = load_live_readings(
                date_range, credentials, catalogue, refresh=args.refresh_cache, no_cache=args.no_cache,
            )
        if manual:
            offer = Tariff("MANUAL", "Manual rate", (args.flat_rate_pence,) * 48,
                           args.standing_charge_pence or 0, None, None, catalogue.cosy.as_of)
            catalogue = Catalogue(catalogue.cosy, (offer,), ())
        render_report(daily_data, catalogue, demo=args.demo, date_range=date_range,
                      manual=manual, unit_only=manual and args.standing_charge_pence is None)
    except (ValueError, requests.RequestException) as exc:
        parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    main()
