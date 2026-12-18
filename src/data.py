"""Fetch Octopus Energy consumption data."""

import math
import os
import random
import re
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta

import requests

from tariffs import Catalogue, Tariff, active_cosy, daily_rates, fixed_candidate, price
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
    period_from: str, period_to: str, credentials: tuple[str, str, str], *, progress=None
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
        "page_size": 1500,
    }
    # Use the API's default newest-first ordering. Explicit order_by=period
    # can produce unstable pages with repeated and skipped readings. Processing
    # sorts the complete response chronologically after validation.

    api_key, mpan, serial_meter = credentials
    url = f"https://api.octopus.energy/v1/electricity-meter-points/{mpan}/meters/{serial_meter}/consumption"
    return _pages(url, params, auth=(api_key, ""), progress=progress)


API = "https://api.octopus.energy/v1"


def _json(url, params=None, auth=None):
    try:
        response = requests.get(url, params=params, auth=auth, timeout=10)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ValueError("Octopus API request failed. Check credentials and connectivity.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Expected an Octopus API object")
    return payload


def _pages(url, params, auth=None, progress=None):
    results = []
    seen = set()
    while url:
        if not isinstance(url, str) or url in seen:
            raise ValueError("Invalid or repeated Octopus pagination link")
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in (
            "api.octopus.energy", "api.oegb-kraken.energy"
        ):
            raise ValueError("Unexpected Octopus pagination host")
        seen.add(url)
        data = _json(url, params, auth)
        if not isinstance(data.get("results"), list):
            raise ValueError("Unexpected API response: results must be a list")
        results.extend(data["results"])
        if progress:
            progress(len(seen), len(results), data.get("count"))
        url = data.get("next")
        params = None
    return results


def _regional_tariff(product, region, now, *, cosy=False):
    if not re.fullmatch(r"[A-Z0-9-]+", product):
        raise ValueError("Invalid product code")
    url = f"{API}/products/{product}/"
    detail = _json(url, {"tariffs_active_at": now.isoformat()})
    regional = detail["single_register_electricity_tariffs"].get(f"_{region}", {})
    tariff = regional.get("direct_debit_monthly")
    if tariff is None:
        return None
    code = f"E-1R-{product}-{region}"
    if tariff["code"] != code:
        raise ValueError("Regional tariff code mismatch")
    day = now.astimezone(LONDON).date()
    records = _pages(url + f"electricity-tariffs/{code}/standard-unit-rates/", {
        "period_from": api_timestamp(utc_midnight(day)),
        "period_to": api_timestamp(utc_midnight(day + timedelta(days=1))),
    })
    rates = daily_rates(records, day)
    if cosy and len(set(rates)) != 3:
        raise ValueError("Expected three current Cosy prices")
    if not cosy and (len(set(rates)) != 1 or rates[0] == 0):
        return None
    fee = tariff.get("exit_fees_inc_vat")
    return Tariff(code, detail["display_name"], rates, price(tariff["standing_charge_inc_vat"]),
                  detail["term"], price(fee) if fee is not None else None, now)


def discover_tariffs(credentials, *, include_offers=True, now=None):
    account = os.getenv("OCTOPUS_ACCOUNT_NUMBER", "").strip()
    if not re.fullmatch(r"A-[A-Za-z0-9]+", account):
        raise ValueError("Set OCTOPUS_ACCOUNT_NUMBER in .env using the A- number on your bill")
    key, mpan, _ = credentials
    now = now or datetime.now(LONDON)
    try:
        payload = _json(f"{API}/accounts/{account}/", auth=(key, ""))
        product, region = active_cosy(payload, mpan, now)
        cosy = _regional_tariff(product, region, now, cosy=True)
        if cosy is None:
            raise ValueError("No monthly Direct Debit prices for your Cosy agreement")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Malformed account or Cosy tariff response") from exc
    offers, failures = [], []
    if include_offers:
        products = _pages(f"{API}/products/", {
            "brand": "OCTOPUS_ENERGY", "is_variable": "false", "is_business": "false",
            "is_prepay": "false", "available_at": now.isoformat(),
        })
        for item in products:
            code = "unknown product"
            try:
                code = item["code"]
                if fixed_candidate(item) and not code.startswith(("COSY-", "ZERO-")):
                    offer = _regional_tariff(code, region, now)
                    if offer:
                        offers.append(offer)
            except (ValueError, KeyError, TypeError, AttributeError):
                failures.append(str(code))
    return Catalogue(cosy, tuple(offers), tuple(failures))


def get_consumption(date_range: DateRange, credentials: tuple[str, str, str], *, progress=None) -> list:
    """Fetch a London date range; validation trims API boundary overlap later."""
    return fetch_consumption(
        api_timestamp(utc_midnight(date_range.start)),
        api_timestamp(utc_midnight(date_range.end)),
        credentials, progress=progress,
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
