"""Fetch Octopus Energy consumption data."""

import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

LONDON = ZoneInfo("Europe/London")


def utc_midnight(local_date):
    """Return the UTC instant at the start of a London calendar day."""
    return datetime.combine(local_date, time.min, tzinfo=LONDON).astimezone(
        timezone.utc
    )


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
    Fetch hourly consumption data from Octopus Energy API.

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
        "order_by": "period",
        "group_by": "hour",
    }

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


def get_today_consumption(credentials: tuple[str, str, str]) -> list:
    """Fetch consumption data for today."""
    today = datetime.now(LONDON).date()
    tomorrow = today + timedelta(days=1)

    period_from = api_timestamp(utc_midnight(today))
    period_to = api_timestamp(utc_midnight(tomorrow))

    return fetch_consumption(period_from, period_to, credentials)


def get_last_week_consumption(
    credentials: tuple[str, str, str], today: date | None = None
) -> list:
    """Fetch consumption data for the last 7 days (ending yesterday)."""
    today = today or datetime.now(LONDON).date()
    week_ago = today - timedelta(days=7)

    period_from = api_timestamp(utc_midnight(week_ago))
    period_to = api_timestamp(utc_midnight(today))

    return fetch_consumption(period_from, period_to, credentials)


def get_demo_consumption() -> list:
    """Return sample readings for the previous seven complete London days."""
    today = datetime.now(LONDON).date()
    demo_data = []
    start = utc_midnight(today - timedelta(days=7))
    end = utc_midnight(today)
    while start < end:
        hour = start.astimezone(LONDON).hour
        # Simulate varying consumption throughout the day
        if 7 <= hour < 9:
            consumption = 1.2  # Morning peak
        elif 12 <= hour < 14:
            consumption = 0.6  # Midday lower
        elif 18 <= hour < 20:
            consumption = 1.5  # Evening peak
        else:
            consumption = 0.4  # Off-peak

        interval_end = start + timedelta(hours=1)

        demo_data.append(
            {
                "consumption": consumption,
                "interval_start": api_timestamp(start),
                "interval_end": api_timestamp(interval_end),
            }
        )
        start = interval_end
    return demo_data
