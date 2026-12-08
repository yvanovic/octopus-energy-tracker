import math
from datetime import datetime

import pandas as pd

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


def process_consumption_data(raw_data: list, flat_rate: float = FLAT_RATE) -> pd.DataFrame:
    """
    Process raw consumption data and calculate costs.

    Returns a DataFrame with hourly consumption, rates, and costs.
    """
    if not isinstance(raw_data, list) or not raw_data:
        raise ValueError("No consumption data available")
    if not math.isfinite(flat_rate) or flat_rate <= 0:
        raise ValueError("Flat rate must be a positive number of pence per kWh")
    if any(
        not isinstance(record, dict)
        or "interval_start" not in record
        or "consumption" not in record
        for record in raw_data
    ):
        raise ValueError("Consumption records must include interval_start and consumption")
    if any(not valid_timestamp(record["interval_start"]) for record in raw_data):
        raise ValueError("Consumption records must have timezone-aware interval_start timestamps")

    df = pd.json_normalize(raw_data)
    df["consumption"] = pd.to_numeric(df["consumption"], errors="coerce")
    if df["consumption"].isna().any() or not df["consumption"].map(math.isfinite).all():
        raise ValueError("Consumption must be a finite number of kWh")
    if (df["consumption"] < 0).any():
        raise ValueError("Consumption cannot be negative")

    # Tariff hours and daily summaries use the London local clock.
    df["datetime"] = pd.to_datetime(df["interval_start"], utc=True, errors="coerce").dt.tz_convert(
        "Europe/London"
    )
    if df["datetime"].isna().any():
        raise ValueError("Consumption records must have valid interval_start timestamps")
    df["date"] = df["datetime"].dt.date
    df["hour"] = df["datetime"].dt.hour
    df["time"] = df["datetime"].dt.strftime("%H:%M")

    # Calculate rate based on tariff
    tariff = df["hour"].apply(get_tariff_for_hour)
    df["rate_pence_per_kwh"] = tariff.apply(lambda period: period["rate"])
    df["period"] = tariff.apply(
        lambda period: f"{period['label']} ({period['rate']:.2f}p)"
    )

    # Calculate costs (consumption is in kWh, rates are in pence)
    df["cost_new"] = (df["consumption"] * df["rate_pence_per_kwh"]) / 100
    df["cost_flat"] = (df["consumption"] * flat_rate) / 100
    df["savings"] = df["cost_flat"] - df["cost_new"]

    # Clean up
    df = df.drop(columns=["interval_end", "interval_start", "datetime"], errors="ignore")

    return df
