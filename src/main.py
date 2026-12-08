import argparse
import math

import matplotlib.pyplot as plt
import requests

from consumption import FLAT_RATE, process_consumption_data
from data import get_demo_consumption, get_last_week_consumption, load_credentials


def positive_flat_rate(value):
    """Parse a positive comparison rate in pence per kWh."""
    try:
        rate = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("flat rate must be a number") from exc
    if not math.isfinite(rate) or rate <= 0:
        raise argparse.ArgumentTypeError("flat rate must be greater than zero")
    return rate


def render_report(daily_data, demo=False, flat_rate=FLAT_RATE):
    if daily_data.empty:
        raise ValueError("No consumption data available for the report")
    # Aggregate by date
    daily_summary = (
        daily_data.groupby("date")
        .agg(
            {
                "consumption": "sum",
                "cost_new": "sum",
                "cost_flat": "sum",
                "savings": "sum",
            }
        )
        .reset_index()
    )

    start_date = daily_summary["date"].min()
    end_date = daily_summary["date"].max()
    date_range = str(start_date) if start_date == end_date else f"{start_date} to {end_date}"

    # Calculate totals
    total_consumption = daily_data["consumption"].sum()
    total_cost_new = daily_data["cost_new"].sum()
    total_cost_flat = daily_data["cost_flat"].sum()
    total_savings = daily_data["savings"].sum()

    # Create figure with 3 subplots for weekly data
    fig, axes = plt.subplots(1, 3, figsize=(16, 6))
    report_title = f"Energy Consumption & Cost Analysis ({date_range})"
    if demo:
        report_title += " — DEMO DATA"
    fig.suptitle(
        report_title,
        fontsize=16,
        fontweight="bold",
    )

    # Convert date to string for better labels
    daily_summary["date_str"] = daily_summary["date"].astype(str)

    # ============ Subplot 1: Daily Consumption ============
    ax1 = axes[0]
    ax1.bar(
        daily_summary["date_str"],
        daily_summary["consumption"],
        color="#3498db",
        edgecolor="black",
        linewidth=0.5,
    )
    ax1.set_xlabel("Date", fontweight="bold")
    ax1.set_ylabel("Consumption (kWh)", fontweight="bold")
    ax1.set_title("Daily Consumption")
    ax1.tick_params(axis="x", rotation=45)
    ax1.grid(axis="y", alpha=0.3)

    # ============ Subplot 2: Daily Cost Comparison ============
    ax2 = axes[1]
    x = range(len(daily_summary))
    width = 0.35
    ax2.bar(
        [i - width / 2 for i in x],
        daily_summary["cost_new"],
        width,
        label="Octopus Cosy Tariff",
        color="#2ecc71",
        edgecolor="black",
        linewidth=0.5,
    )
    ax2.bar(
        [i + width / 2 for i in x],
        daily_summary["cost_flat"],
        width,
        label=f"Flat Rate ({flat_rate:.2f}p)",
        color="#95a5a6",
        edgecolor="black",
        linewidth=0.5,
    )
    ax2.set_xlabel("Date", fontweight="bold")
    ax2.set_ylabel("Cost (£)", fontweight="bold")
    ax2.set_title("Daily Cost: Octopus vs Flat Rate")
    ax2.set_xticks(x)
    ax2.set_xticklabels(daily_summary["date_str"], rotation=45)
    ax2.legend()
    ax2.grid(axis="y", alpha=0.3)

    # ============ Subplot 3: Daily Savings ============
    ax3 = axes[2]
    colors = ["#2ecc71" if s > 0 else "#e74c3c" for s in daily_summary["savings"]]
    ax3.bar(
        daily_summary["date_str"],
        daily_summary["savings"],
        color=colors,
        edgecolor="black",
        linewidth=0.5,
    )
    ax3.axhline(y=0, color="black", linestyle="-", linewidth=0.8)
    ax3.set_xlabel("Date", fontweight="bold")
    ax3.set_ylabel("Savings (£)", fontweight="bold")
    ax3.set_title("Daily Savings vs Flat Rate")
    ax3.tick_params(axis="x", rotation=45)
    ax3.grid(axis="y", alpha=0.3)

    plt.tight_layout()

    # Print summary statistics
    print("\n" + "=" * 60)
    print(f"ENERGY SUMMARY ({date_range})" + (" — DEMO DATA" if demo else ""))
    print("=" * 60)
    print(f"Total Consumption:     {total_consumption:.2f} kWh")
    print(f"Days with Readings:    {len(daily_summary)}")
    print(f"Average per Day:       {total_consumption/len(daily_summary):.2f} kWh")
    print(f"Octopus Total Cost:    £{total_cost_new:.2f}")
    print(f"Flat Rate Total Cost:  £{total_cost_flat:.2f}")
    savings_percent = f"{total_savings/total_cost_flat*100:.1f}%" if total_cost_flat else "n/a"
    print(f"Total Savings:         £{total_savings:.2f} ({savings_percent})")
    print("=" * 60)

    # Daily breakdown
    print("\nDAILY BREAKDOWN:")
    print("-" * 60)
    print(
        f"{'Date':<12} {'Consumption':>12} {'Octopus':>12} {'Flat Rate':>12} {'Savings':>12}"
    )
    print("-" * 60)
    for _, row in daily_summary.iterrows():
        print(
            f"{row['date_str']:<12} {row['consumption']:>11.2f}kWh £{row['cost_new']:>10.2f} £{row['cost_flat']:>10.2f} £{row['savings']:>10.2f}"
        )
    print("=" * 60 + "\n")

    # Breakdown by tariff period
    print("TARIFF PERIOD BREAKDOWN (Displayed Dates):")
    print("-" * 60)
    for period in daily_data["period"].unique():
        period_data = daily_data[daily_data["period"] == period]
        consumption = period_data["consumption"].sum()
        cost_octopus = period_data["cost_new"].sum()
        cost_flat = period_data["cost_flat"].sum()
        print(
            f"{period:25} | {consumption:7.2f} kWh | £{cost_octopus:7.2f} vs £{cost_flat:7.2f}"
        )

    print("=" * 60 + "\n")
    print("📊 Visualization displayed. Close the window to exit.")
    print("=" * 60 + "\n")

    plt.show(block=True)


def main(argv=None):
    """Load credentials, fetch readings, calculate costs, and present the report."""
    parser = argparse.ArgumentParser(description="Show the last seven days of electricity consumption.")
    parser.add_argument("--demo", action="store_true", help="Use sample readings without API credentials")
    parser.add_argument(
        "--flat-rate-pence",
        type=positive_flat_rate,
        default=FLAT_RATE,
        metavar="PENCE",
        help=f"Comparison flat rate in pence per kWh (default: {FLAT_RATE:.2f})",
    )
    args = parser.parse_args(argv)

    if args.demo:
        records = get_demo_consumption()
    else:
        try:
            credentials = load_credentials()
            records = get_last_week_consumption(credentials)
        except (ValueError, requests.RequestException) as exc:
            parser.exit(1, f"error: {exc}\n")
        if not records:
            parser.exit(1, "error: No consumption data available for the last seven days.\n")

    try:
        daily_data = process_consumption_data(records, flat_rate=args.flat_rate_pence)
    except ValueError as exc:
        parser.exit(1, f"error: {exc}\n")
    render_report(daily_data, demo=args.demo, flat_rate=args.flat_rate_pence)


if __name__ == "__main__":
    main()
