"""Fetch Octopus Energy consumption data."""

import math
import os
import random
from datetime import date, datetime, timedelta

import requests

from periods import DateRange, LONDON, select_date_range, utc_midnight


def api_timestamp(instant):
    return instant.isoformat().replace("+00:00", "Z")


def load_credentials() -> tuple[str, str, str]:
    """Read credentials when the application starts, not during import."""
    credentials = (
        os.getenv("OCTOPUS_API_KEY", ""),
        os.getenv("OCTOPUS_MPAN", ""),
        os.getenv("OCTOPUS_SERIAL_METER", ""),
    )
    if not all(credentials):
        raise ValueError(
            "Missing Octopus credentials. Set OCTOPUS_API_KEY, OCTOPUS_MPAN, and OCTOPUS_SERIAL_METER"
        )
    return credentials


def fetch_consumption(
    period_from: str, period_to: str, credentials: tuple[str, str, str]
) -> list:
    """
    Fetch half-hourly consumption data from Octopus Energy API.

    Args:
        period_from: ISO format date string (e.g., "2025-08-01T00:00:00Z")
        period_to: ISO format date string (e.g., "2025-08-02T00:00:00Z")

    Returns:
        List of consumption records
    """
    params = {
        "period_from": period_from,
        "period_to": period_to,
        "page_size": 100,
    }
    # Use the API's default newest-first ordering. Explicit order_by=period
    # can produce unstable pages with repeated and skipped readings. Processing
    # sorts the complete response chronologically after validation.

    api_key, mpan, serial_meter = credentials
    url = f"https://api.octopus.energy/v1/electricity-meter-points/{mpan}/meters/{serial_meter}/consumption"
    results = []
    while url:
        response = requests.get(url, params=params, auth=(api_key, ""), timeout=10)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ValueError(
                "Unexpected consumption API response: results must be a list"
            )
        results.extend(data["results"])
        url = data.get("next")
        if url is not None and not isinstance(url, str):
            raise ValueError("Unexpected consumption API response: next must be a URL")
        params = None  # Pagination links already contain the query parameters.
    return results


def get_consumption(date_range: DateRange, credentials: tuple[str, str, str]) -> list:
    """Fetch a London date range; validation trims API boundary overlap later."""
    return fetch_consumption(
        api_timestamp(utc_midnight(date_range.start)),
        api_timestamp(utc_midnight(date_range.end)),
        credentials,
    )


def get_today_consumption(credentials: tuple[str, str, str]) -> list:
    today = datetime.now(LONDON).date()
    return get_consumption(DateRange(today, today + timedelta(days=1)), credentials)


def get_last_week_consumption(
    credentials: tuple[str, str, str], today: date | None = None
) -> list:
    return get_consumption(select_date_range(today=today), credentials)


def get_demo_consumption(date_range: DateRange | None = None) -> list:
    """Return repeatable sample usage with daily and seasonal variation."""
    date_range = date_range or select_date_range()
    demo_data = []
    start = utc_midnight(date_range.start)
    end = utc_midnight(date_range.end)
    previous_day = None
    while start < end:
        local_time = start.astimezone(LONDON)
        local_day = local_time.date()
        if local_day != previous_day:
            # Illustrative winter heating demand, not a forecast of household use.
            year_start = date(local_day.year, 1, 1)
            days_in_year = (date(local_day.year + 1, 1, 1) - year_start).days
            season = 1 + 0.35 * math.cos(
                2 * math.pi * (local_day - year_start).days / days_in_year
            )
            weekend = 1.1 if local_day.weekday() >= 5 else 1.0
            # Seed by date so overlapping reports contain identical readings.
            variation = random.Random(local_day.toordinal()).uniform(0.85, 1.15)
            daily_factor = season * weekend * variation
            previous_day = local_day
        hour = local_time.hour
        if 7 <= hour < 9:
            hourly_consumption = 1.2
        elif 12 <= hour < 14:
            hourly_consumption = 0.6
        elif 18 <= hour < 20:
            hourly_consumption = 1.5
        else:
            hourly_consumption = 0.4
        interval_end = start + timedelta(minutes=30)
        demo_data.append({
            "consumption": round(hourly_consumption * daily_factor / 2, 3),
            "interval_start": api_timestamp(start),
            "interval_end": api_timestamp(interval_end),
        })
        start = interval_end
    return demo_data
