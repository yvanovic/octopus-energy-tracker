import argparse
import math

import matplotlib.pyplot as plt
import requests

from consumption import FLAT_RATE, compare_unit_costs, process_consumption_data, summarize_consumption
from data import discover_tariffs, get_consumption, get_demo_consumption, load_credentials
from periods import select_date_range


def positive_flat_rate(value):
    """Parse a positive comparison rate in pence per kWh."""
    try:
        rate = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("flat rate must be a number") from exc
    if not math.isfinite(rate) or rate <= 0:
        raise argparse.ArgumentTypeError("flat rate must be greater than zero")
    return rate


def render_report(daily_data, demo=False, flat_rate=FLAT_RATE, date_range=None):
    summary, date_range = summarize_consumption(daily_data, date_range)
    comparison = compare_unit_costs(summary, daily_data.attrs.get("cosy"), flat_rate)
    complete = comparison.savings is not None
    frequency = date_range.granularity.capitalize()
    labels = summary.index.tolist()
    status = " — PARTIAL PERIOD (through yesterday)" if date_range.partial else ""
    if not complete:
        status += " — INCOMPLETE READINGS"
    if demo:
        status += " — DEMO DATA"

    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    fig.suptitle(f"Energy Consumption & Cost Analysis ({date_range.label}){status}",
                 fontsize=13, fontweight="bold")
    x = list(range(len(summary)))
    axes[0].bar(x, summary["consumption"], color="#3498db")
    axes[0].set_title(f"{frequency} Consumption (observed)")
    axes[0].set_ylabel("Consumption (kWh)")
    width = 0.38
    axes[1].bar([i - width / 2 for i in x], summary["cost_cosy"], width,
                label="Cosy rates", color="#2ecc71")
    axes[1].bar([i + width / 2 for i in x], summary["cost_flat"], width,
                label=f"Flat rate ({flat_rate:.2f}p)", color="#95a5a6")
    axes[1].set_title(f"{frequency} Unit Costs (observed)")
    axes[1].set_ylabel("Cost (£)")
    axes[1].legend()
    axes[2].set_title(f"{frequency} Cosy Savings vs Flat Rate")
    axes[2].set_ylabel("Savings (£)")
    complete_periods = summary.loc[summary["complete"]]
    if not complete_periods.empty:
        savings_x = [i for i, full in enumerate(summary["complete"]) if full]
        axes[2].bar(savings_x, complete_periods["savings"], color=[
            "#2ecc71" if value > 0 else "#e74c3c" for value in complete_periods["savings"]
        ])
        axes[2].axhline(0, color="black", linewidth=0.8)
    else:
        axes[2].text(0.5, 0.5, "Savings unavailable\nIncomplete consumption coverage",
                     ha="center", va="center", transform=axes[2].transAxes)
    # Mark incomplete buckets, including wholly absent days/months.
    tick_labels = [label + (" *" if not full else "")
                   for label, full in zip(labels, summary["complete"])]
    for ax in axes:
        ax.set_xticks(x)
        ax.set_xticklabels(tick_labels, rotation=60, ha="right", fontsize=8)
        ax.set_xlabel("Date" if date_range.granularity == "daily" else "Month")
        ax.grid(axis="y", alpha=0.3)
    footnote = "Selected prices; unit costs only. Positive savings mean Cosy is cheaper."
    if not complete:
        footnote += "  * Incomplete readings; missing usage is not zero."
    fig.text(0.5, 0.02, footnote, ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))

    total_consumption = daily_data["consumption"].sum()
    total_cost_cosy = comparison.cosy_unit_cost
    total_cost_flat = comparison.flat_unit_cost
    total_savings = comparison.savings
    received, expected = comparison.received, comparison.expected
    print(f"\nENERGY SUMMARY ({date_range.label}){status}")
    print(f"Consumption (observed): {total_consumption:.2f} kWh")
    print(f"Days with Readings:    {daily_data['date'].nunique()} / {date_range.days}")
    print(f"Half-hour coverage:    {received}/{expected} ({received/expected:.1%})")
    duplicates_removed = daily_data.attrs.get("duplicates_removed", 0)
    if duplicates_removed:
        print(f"Identical duplicate readings removed: {duplicates_removed}")
    if complete:
        print(f"Average per Day:       {total_consumption/date_range.days:.2f} kWh")
    print(f"Cosy unit cost (observed): £{total_cost_cosy:.2f}")
    print(f"Flat unit cost (observed): £{total_cost_flat:.2f}")
    if complete:
        percent = f"{total_savings/total_cost_flat*100:.1f}%" if total_cost_flat else "n/a"
        print(f"Cosy Savings vs Flat:  £{total_savings:.2f} ({percent})")
    else:
        print("Savings unavailable for the full period: incomplete consumption coverage; missing usage is not zero.")
    print("Selected prices, not historical billed costs. Standing charges are excluded.")
    print(f"\n{frequency.upper()} BREAKDOWN (observed usage and unit costs):")
    print(f"{'Period':<12} {'kWh':>10} {'Cosy (£)':>12} {'Flat (£)':>12} {'Savings (£)':>12} {'Coverage':>14}")
    for label, row in summary.iterrows():
        if row["received"] == 0:
            values = ["missing"] * 3
        else:
            values = [f"{row[key]:.2f}" for key in ("consumption", "cost_cosy", "cost_flat")]
        saving = f"{row['savings']:.2f}" if row["complete"] else "n/a"
        coverage = f"{int(row['received'])}/{int(row['expected'])}"
        print(f"{label:<12} {values[0]:>10} {values[1]:>12} {values[2]:>12} {saving:>12} {coverage:>14}")
    print("\nTARIFF PERIOD BREAKDOWN (observed readings):")
    for period, rows in daily_data.groupby("period", sort=False):
        print(f"{period:25} | {rows['consumption'].sum():7.2f} kWh | "
              f"£{rows['cost_cosy'].sum():7.2f} vs £{rows['cost_flat'].sum():7.2f}")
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


def main(argv=None):
    """Load credentials, fetch readings, calculate costs, and present the report."""
    parser = argparse.ArgumentParser(description="Show electricity consumption for complete London days (default: last seven days).")
    parser.add_argument("--list-tariffs", action="store_true",
                        help="Show current Cosy and regional fixed prices without fetching readings")
    parser.add_argument("--demo", action="store_true", help="Use sample readings without API credentials")
    parser.add_argument(
        "--flat-rate-pence",
        type=positive_flat_rate,
        default=FLAT_RATE,
        metavar="PENCE",
        help=f"Comparison flat rate in pence per kWh (default: {FLAT_RATE:.2f})",
    )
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

    if args.list_tariffs and args.demo:
        parser.error("--list-tariffs requires a live account")
    if args.demo:
        records = get_demo_consumption(date_range)
    else:
        try:
            credentials = load_credentials()
            catalogue = discover_tariffs(credentials, include_offers=args.list_tariffs)
            if args.list_tariffs:
                print_tariffs(catalogue)
                return
            print(f"Cosy prices from {catalogue.cosy.code} as of {catalogue.cosy.as_of:%Y-%m-%d}")
            records = get_consumption(date_range, credentials)
        except (ValueError, requests.RequestException) as exc:
            parser.exit(1, f"error: {exc}\n")
        if not records:
            parser.exit(1, "error: No consumption data available for the selected dates.\n")

    try:
        daily_data = process_consumption_data(
            records, flat_rate=args.flat_rate_pence, date_range=date_range,
            cosy=None if args.demo else catalogue.cosy,
        )
    except ValueError as exc:
        parser.exit(1, f"error: {exc}\n")
    render_report(daily_data, demo=args.demo, flat_rate=args.flat_rate_pence, date_range=date_range)


if __name__ == "__main__":
    main()
