import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

from tariffs import Catalogue, Tariff
from periods import DateRange, utc_midnight

# Octopus Energy tariff rates (pence per kWh) by hour
TARIFF_RATES = {
    "shoulder": {
        "label": "Shoulder",
        "hours": set(range(4, 7)) | set(range(13, 16)) | set(range(22, 24)),
        "rate": 14.12,
    },
    "off_peak_night": {"label": "Off-peak", "hours": set(range(0, 4)), "rate": 28.80},
    "mid_peak": {"label": "Mid-peak", "hours": set(range(7, 13)), "rate": 28.80},
    "off_peak_evening": {"label": "Off-peak", "hours": set(range(19, 22)), "rate": 28.80},
    "peak_evening": {"label": "Peak", "hours": set(range(16, 19)), "rate": 43.19},
}

FLAT_RATE = 28.43  # Default flat-rate comparison, in pence per kWh


def get_tariff_for_hour(hour: int) -> dict:
    """Return the configured tariff period for a London local hour."""
    for period in TARIFF_RATES.values():
        if hour in period["hours"]:
            return period
    raise ValueError(f"Invalid tariff hour: {hour}")


def get_rate_for_hour(hour: int) -> float:
    """Return the unit rate (pence per kWh) for a given hour."""
    return get_tariff_for_hour(hour)["rate"]


def valid_timestamp(value) -> bool:
    """Accept ISO timestamps only when they include a UTC offset."""
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def process_consumption_data(
    raw_data: list, flat_rate: float | None = FLAT_RATE, date_range: DateRange | None = None,
    *, cosy: Tariff | None = None,
) -> pd.DataFrame:
    """
    Process raw consumption data and calculate costs.

    Returns a DataFrame with half-hourly consumption, rates, and costs.
    """
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("No consumption data available")
    if flat_rate is not None and (not math.isfinite(flat_rate) or flat_rate <= 0):
        raise ValueError("Flat rate must be a positive number of pence per kWh")
    if any(
        not isinstance(record, dict)
        or "interval_start" not in record
        or "interval_end" not in record
        or "consumption" not in record
        for record in raw_data
    ):
        raise ValueError("Consumption records must include interval_start, interval_end, and consumption")
    for field in ("interval_start", "interval_end"):
        if any(not valid_timestamp(record[field]) for record in raw_data):
            raise ValueError(f"Consumption records must have timezone-aware {field} timestamps")

    df = pd.json_normalize(raw_data)
    for field in ("interval_start", "interval_end"):
        # Parse separately to accept mixed valid ISO offsets and precisions.
        df[field] = pd.to_datetime(
            df[field].map(lambda value: datetime.fromisoformat(value.replace("Z", "+00:00"))),
            utc=True, errors="coerce",
        )
        if df[field].isna().any():
            raise ValueError(f"Consumption records must have valid {field} timestamps")
    if date_range is not None:
        df = df.loc[
            (df["interval_start"] >= utc_midnight(date_range.start))
            & (df["interval_start"] < utc_midnight(date_range.end))
        ].copy()
    if df.empty:
        raise ValueError("No consumption data available for the selected dates")
    if ((df["interval_end"] - df["interval_start"]) != pd.Timedelta(minutes=30)).any():
        raise ValueError("Consumption intervals must be exactly 30 minutes")
    if (df["interval_start"] != df["interval_start"].dt.floor("30min")).any():
        raise ValueError("Consumption intervals must start on a half-hour boundary")
    df = df.sort_values("interval_start").reset_index(drop=True)
    df["consumption"] = pd.to_numeric(df["consumption"], errors="coerce")
    if df["consumption"].isna().any() or not df["consumption"].map(math.isfinite).all():
        raise ValueError("Consumption must be a finite number of kWh")
    if (df["consumption"] < 0).any():
        raise ValueError("Consumption cannot be negative")

    # Repeated API records are safe to collapse only when their normalized
    # boundaries and consumption agree. Never pick between conflicting values.
    original_count = len(df)
    df = df.drop_duplicates(subset=["interval_start", "interval_end", "consumption"])
    if df["interval_start"].duplicated().any():
        raise ValueError(
            "Conflicting consumption readings for the same interval; "
            "cannot choose a reliable value"
        )
    duplicates_removed = original_count - len(df)
    df = df.reset_index(drop=True)

    df["datetime"] = df["interval_start"].dt.tz_convert("Europe/London")
    df["date"] = df["datetime"].dt.date
    df["hour"] = df["datetime"].dt.hour
    df["time"] = df["datetime"].dt.strftime("%H:%M")

    if cosy is None:  # Offline demo
        tariff = df["hour"].apply(get_tariff_for_hour)
        df["rate_pence_per_kwh"] = tariff.apply(lambda period: period["rate"])
        df["period"] = tariff.apply(
            lambda period: f"{period['label']} ({period['rate']:.2f}p)"
        )
    else:
        slots = df["hour"] * 2 + df["datetime"].dt.minute // 30
        df["rate_pence_per_kwh"] = slots.map(cosy.rates.__getitem__)
        labels = dict(zip(sorted(set(cosy.rates)), ("Cosy", "Standard", "Peak")))
        df["period"] = df["rate_pence_per_kwh"].map(
            lambda rate: f"{labels[rate]} ({rate:.4f}p)"
        )

    # Calculate costs (consumption is in kWh, rates are in pence)
    df["cost_cosy"] = (df["consumption"] * df["rate_pence_per_kwh"]) / 100
    if flat_rate is not None:
        df["cost_flat"] = df["consumption"] * flat_rate / 100
        df["savings"] = df["cost_cosy"] - df["cost_flat"]
    df.attrs["cosy"] = cosy
    df.attrs["duplicates_removed"] = duplicates_removed

    return df


def demo_catalogue():
    now = datetime.now(timezone.utc)
    schedule = tuple(get_rate_for_hour(slot // 2) for slot in range(48))
    cosy = Tariff("DEMO-COSY", "Demo Cosy", schedule, 45, None, 0, now)
    offers = (
        Tariff("DEMO-12", "Demo Fixed 12M", (27.0,) * 48, 48, 12, 5000, now),
        Tariff("DEMO-18", "Demo Fixed 18M", (28.5,) * 48, 41, 18, 7500, now),
    )
    return Catalogue(cosy, offers, ())


@dataclass(frozen=True)
class ComparisonResult:
    offer: Tariff
    energy: float
    standing: float
    cosy_total: float

    @property
    def total(self):
        return self.energy + self.standing

    @property
    def savings(self):
        return round(self.cosy_total - self.total, 10)

    @property
    def percent(self):
        return 100 * self.savings / self.cosy_total if self.cosy_total else None


def compare_offers(summary, catalogue, *, unit_only=False):
    """Price complete periods. Never select a winner from incomplete coverage."""
    costs = summary.copy()
    days = costs["days"] if not unit_only else 0
    costs["cosy_total"] = costs["cost_cosy"] + days * catalogue.cosy.standing_pence / 100
    complete = bool(costs["complete"].all())
    offers = sorted(catalogue.offers, key=lambda offer: offer.code)
    ranking = []
    if complete:
        kwh = costs["consumption"].sum()
        day_count = 0 if unit_only else costs["days"].sum()
        for offer in offers:
            ranking.append(ComparisonResult(
                offer, kwh * offer.rates[0] / 100,
                day_count * offer.standing_pence / 100, costs["cosy_total"].sum(),
            ))
        ranking.sort(key=lambda result: round(result.total, 10))

    # Incomplete ranges still have useful day/month comparisons for a single
    # consistent reference offer, chosen by code without using partial costs.
    reference = ranking[0].offer if ranking else next(iter(offers), None)
    if reference:
        costs["fixed_total"] = (
            costs["consumption"] * reference.rates[0] + days * reference.standing_pence
        ) / 100
    else:
        costs["fixed_total"] = float("nan")
    costs.loc[~costs["complete"], ["cosy_total", "fixed_total"]] = float("nan")
    costs["savings"] = (costs["cosy_total"] - costs["fixed_total"]).round(10)
    return costs, ranking, reference


def summarize_consumption(readings, date_range=None):
    """Aggregate observed values, keeping absent periods as NaN rather than zero."""
    if readings.empty:
        raise ValueError("No consumption data available for the report")
    date_range = date_range or DateRange(
        readings["date"].min(), readings["date"].max() + timedelta(days=1)
    )
    expected = pd.date_range(
        utc_midnight(date_range.start), utc_midnight(date_range.end),
        freq="30min", inclusive="left",
    ).tz_convert("Europe/London")
    pattern = "%Y-%m-%d" if date_range.granularity == "daily" else "%Y-%m"
    expected_counts = pd.Series(expected.strftime(pattern)).value_counts().sort_index()
    groups = readings.groupby(readings["datetime"].dt.strftime(pattern))
    columns = ["consumption", "cost_cosy"]
    if "cost_flat" in readings:
        columns.extend(["cost_flat", "savings"])
    summary = groups[columns].sum(min_count=1)
    summary = summary.reindex(expected_counts.index)
    calendar = pd.date_range(date_range.start, date_range.end, inclusive="left")
    summary["days"] = pd.Series(calendar.strftime(pattern)).value_counts()
    summary["expected"] = expected_counts
    summary["received"] = groups.size().reindex(summary.index, fill_value=0)
    summary["complete"] = summary["received"] == summary["expected"]
    # Incomplete usage must not be presented as full-period savings.
    if "savings" in summary:
        summary.loc[~summary["complete"], "savings"] = float("nan")
    summary.index.name = "period"
    return summary, date_range
