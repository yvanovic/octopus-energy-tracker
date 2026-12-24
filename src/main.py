import argparse
import math
import sys
from dataclasses import dataclass

import matplotlib.pyplot as plt
import pandas as pd
import requests

from consumption import (
    ComparisonResult,
    compare_offers,
    demo_catalogue,
    process_consumption_data,
    summarize_consumption,
)
from data import discover_tariffs, get_consumption, get_demo_consumption, load_credentials
from periods import DateRange, select_date_range
from reading_cache import ReadingCache
from tariffs import Catalogue, Tariff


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


@dataclass(frozen=True)
class Report:
    """Shared results for the chart and terminal output."""

    summary: pd.DataFrame
    date_range: DateRange
    catalogue: Catalogue
    ranking: list[ComparisonResult]
    reference: Tariff | None
    demo: bool
    unit_only: bool
    manual: bool

    @property
    def complete(self):
        return bool(self.summary["complete"].all())

    @property
    def basis(self):
        return "Unit costs only" if self.unit_only else "Energy and standing charges"

    @property
    def status(self):
        flags = []
        if self.date_range.partial:
            flags.append("PARTIAL PERIOD (through yesterday)")
        if not self.complete:
            flags.append("INCOMPLETE READINGS")
        if self.catalogue.failures:
            flags.append("INCOMPLETE CATALOGUE")
        if self.demo:
            flags.append("DEMO DATA")
        return "".join(f" — {flag}" for flag in flags)


def plot_costs(ax, positions, periods, reference):
    if periods.empty:
        return

    width = 0.38
    ax.bar(positions - width / 2, periods["cosy_total"], width, label="Cosy", color="#4477aa")
    if reference:
        ax.bar(positions + width / 2, periods["fixed_total"], width,
               label=reference.name, color="#eeaa55")
    ax.margins(y=0.18)
    ax.legend(loc="upper center", ncol=2, fontsize=9)


def plot_savings(ax, positions, periods, reference):
    if periods.empty or not reference:
        reason = "No matching fixed offers" if not reference else "Incomplete consumption coverage"
        ax.text(0.5, 0.5, reason, ha="center", transform=ax.transAxes)
        return

    colors = ["#15876b" if value >= 0 else "#c64945" for value in periods["savings"]]
    ax.bar(positions, periods["savings"], color=colors)
    ax.axhline(0, color="black", linewidth=0.8)


def format_chart(fig, axes, report):
    summary = report.summary
    ticks = [label if full else f"{label} *" for label, full in summary["complete"].items()]
    for ax in axes:
        ax.set_xlim(-0.6, len(ticks) - 0.4)
        ax.set_xticks(range(len(ticks)))
        ax.set_xticklabels(ticks, rotation=60, ha="right", fontsize=8)
        ax.set_xlabel("Date" if report.date_range.granularity == "daily" else "Month")
        ax.grid(axis="y", alpha=0.3)

    footnote = "Positive savings mean switching costs less. Exit fees and incentives excluded."
    if not report.complete:
        footnote += "  * Incomplete readings. No full-period ranking."
    fig.text(0.5, 0.02, footnote, ha="center", fontsize=9)
    fig.tight_layout(rect=(0, 0.05, 1, 0.96))


def plot_report(report):
    summary = report.summary
    frequency = report.date_range.granularity.capitalize()
    label = report.reference.name if report.reference else "No fixed offer"
    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    usage, costs, savings = axes
    fig.suptitle(
        f"{report.date_range.label}{report.status}\nCosy vs {label}  |  {report.basis}",
        fontsize=13, fontweight="bold",
    )
    usage.bar(range(len(summary)), summary["consumption"], color="#3498db")
    usage.set_title(f"{frequency} Consumption (observed)")
    usage.set_ylabel("Consumption (kWh)")
    costs.set_title(f"{frequency} costs (£)")
    savings.set_title(f"{frequency} savings from switching (£)")

    # Keep gaps at their original dates when plotting only complete periods.
    complete = summary.loc[summary["complete"]]
    positions = summary.index.get_indexer(complete.index)
    plot_costs(costs, positions, complete, report.reference)
    plot_savings(savings, positions, complete, report.reference)
    format_chart(fig, axes, report)


def print_coverage(report, readings):
    total = readings["consumption"].sum()
    received = int(report.summary["received"].sum())
    expected = int(report.summary["expected"].sum())
    days = report.date_range.days
    print(f"\nENERGY SUMMARY ({report.date_range.label}){report.status}")
    print(f"Consumption (observed): {total:.2f} kWh")
    print(f"Days with Readings:    {readings['date'].nunique()} / {days}")
    print(f"Half-hour coverage:    {received}/{expected} ({received/expected:.1%})")
    duplicates = readings.attrs.get("duplicates_removed", 0)
    if duplicates:
        print(f"Identical duplicate readings removed: {duplicates}")
    if report.complete:
        print(f"Average per Day:       {total/days:.2f} kWh")


def print_costs(report):
    cosy = report.catalogue.cosy
    rates = " / ".join(f"{rate:.4f}" for rate in sorted(set(cosy.rates)))
    print(f"{report.basis} at current prices, before exit fees or incentives. "
          "Positive means switching saves money.")
    print(f"{cosy.name} ({cosy.code}) | {cosy.as_of.isoformat(timespec='seconds')} | {rates}p/kWh")
    if not report.unit_only:
        print(f"Cosy standing charge: {cosy.standing_pence:.4f}p/day")
    if report.complete:
        print(f"Cosy total: £{report.summary['cosy_total'].sum():.2f}")
    else:
        print("Savings unavailable for the full period: incomplete consumption coverage; "
              "missing usage is not zero.")
        print("No ranking. Costs and savings shown only for complete periods.")


def print_comparisons(report):
    if report.catalogue.failures:
        print("Incomplete ranking. Failed lookups: " + ", ".join(report.catalogue.failures))
    if not report.ranking:
        return
    print("Manual comparison" if report.manual else "Fixed offers by total cost (lowest first)")
    print(f"{'Tariff':<32} {'Energy':>10} {'Standing':>10} {'Total':>10} {'Switch savings':>19}")
    for result in report.ranking:
        offer = result.offer
        percent = f"{result.percent:.1f}%" if result.percent is not None else "n/a"
        standing = "excluded" if report.unit_only else f"£{result.standing:.2f}"
        savings = f"£{result.savings:.2f} ({percent})"
        print(f"{offer.code:<32} £{result.energy:>9.2f} {standing:>10} £{result.total:>9.2f} {savings:>19}")
        details = f"  {offer.name} | {offer.rates[0]:.4f}p/kWh"
        if not report.unit_only:
            details += f" | {offer.standing_pence:.4f}p/day"
        if not report.manual:
            fee = "unpublished" if offer.exit_fee_pence is None else f"£{offer.exit_fee_pence / 100:.2f}"
            details += f" | {offer.term_months} months | exit fee {fee}"
        print(details)


def print_breakdown(report):
    reference = report.reference
    if reference:
        print(f"Breakdown comparison: {reference.name} ({reference.code}), {reference.rates[0]:.4f}p/kWh")
        if not report.complete and not report.manual:
            print("Reference chosen by tariff code, without ranking.")
    else:
        print("No matching fixed offers found. Switching savings unavailable.")

    print(f"\n{report.date_range.granularity.upper()} BREAKDOWN:")
    print(f"{'Period':<12} {'kWh':>10} {'Cosy (£)':>12} {'Fixed (£)':>12} {'Savings (£)':>12} {'Coverage':>14}")
    for row in report.summary.itertuples():
        usage = f"{row.consumption:.2f}" if row.received else "missing"
        cosy = f"{row.cosy_total:.2f}" if row.complete else "n/a"
        fixed = f"{row.fixed_total:.2f}" if row.complete and reference else "n/a"
        savings = f"{row.savings:.2f}" if row.complete and reference else "n/a"
        coverage = f"{row.received}/{row.expected}"
        print(f"{row.Index:<12} {usage:>10} {cosy:>12} {fixed:>12} {savings:>12} {coverage:>14}")


def print_tariff_periods(readings):
    print("\nCOSY ENERGY ONLY (observed readings):")
    for period, rows in readings.groupby("period", sort=False):
        print(f"{period:25} | {rows['consumption'].sum():7.2f} kWh | "
              f"£{rows['cost_cosy'].sum():7.2f}")


def render_report(daily_data, catalogue, demo=False, date_range=None, *, unit_only=False, manual=False):
    summary, date_range = summarize_consumption(daily_data, date_range)
    costs, ranking, reference = compare_offers(summary, catalogue, unit_only=unit_only)
    report = Report(
        summary=costs, date_range=date_range, catalogue=catalogue, ranking=ranking,
        reference=reference, demo=demo, unit_only=unit_only, manual=manual,
    )

    plot_report(report)
    print_coverage(report, daily_data)
    print_costs(report)
    print_comparisons(report)
    print_breakdown(report)
    print_tariff_periods(daily_data)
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


def build_parser():
    parser = argparse.ArgumentParser(
        description="Show electricity consumption for complete London days (default: last seven days)."
    )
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
    return parser


def parse_options(parser, argv):
    args = parser.parse_args(argv)
    try:
        date_range = select_date_range(
            month=args.month, year=args.year, last_12_months=args.last_12_months,
            start=args.start, end=args.end,
        )
    except ValueError as exc:
        parser.error(str(exc))

    manual = args.flat_rate_pence is not None
    if not manual and args.standing_charge_pence is not None:
        parser.error("--standing-charge-pence requires --flat-rate-pence")
    if args.list_tariffs and (args.demo or manual):
        parser.error("--list-tariffs requires a live account without manual prices")
    return args, date_range


def manual_catalogue(cosy, rate, standing_pence):
    offer = Tariff(
        code="MANUAL", name="Manual rate", rates=(rate,) * 48,
        standing_pence=standing_pence or 0, term_months=None,
        exit_fee_pence=None, as_of=cosy.as_of,
    )
    return Catalogue(cosy, (offer,), ())


def run_report(args, date_range):
    manual = args.flat_rate_pence is not None
    if args.demo:
        catalogue = demo_catalogue()
        readings = process_consumption_data(
            get_demo_consumption(date_range), flat_rate=None,
            date_range=date_range, cosy=catalogue.cosy,
        )
    else:
        credentials = load_credentials()
        progress("Fetching current Cosy prices…" if manual else "Fetching Cosy and regional fixed prices…")
        catalogue = discover_tariffs(credentials, include_offers=not manual)
        if args.list_tariffs:
            print_tariffs(catalogue)
            return
        readings = load_live_readings(
            date_range, credentials, catalogue, refresh=args.refresh_cache, no_cache=args.no_cache,
        )

    # Omitting the charge excludes both standing charges. An explicit zero is a real quote.
    unit_only = manual and args.standing_charge_pence is None
    if manual:
        catalogue = manual_catalogue(catalogue.cosy, args.flat_rate_pence, args.standing_charge_pence)
    render_report(
        readings, catalogue, demo=args.demo, date_range=date_range,
        manual=manual, unit_only=unit_only,
    )


def main(argv=None):
    parser = build_parser()
    args, date_range = parse_options(parser, argv)
    try:
        run_report(args, date_range)
    except (ValueError, requests.RequestException) as exc:
        parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    main()
