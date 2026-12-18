"""Tariff snapshots and validation for Octopus electricity imports."""

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from periods import LONDON, utc_midnight


@dataclass(frozen=True)
class Tariff:
    code: str
    name: str
    rates: tuple[float, ...]  # VAT-inclusive p/kWh, indexed by London half-hour
    standing_pence: float
    term_months: int | None
    exit_fee_pence: float | None
    as_of: datetime


@dataclass(frozen=True)
class Catalogue:
    cosy: Tariff
    offers: tuple[Tariff, ...]
    failures: tuple[str, ...]


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Invalid tariff timestamp")
    instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if instant.tzinfo is None:
        raise ValueError("Tariff timestamp lacks a UTC offset")
    return instant


def active_cosy(account, mpan, now):
    codes = []
    for prop in account["properties"]:
        for point in prop["electricity_meter_points"]:
            if point["mpan"] != mpan or point["is_export"]:
                continue
            for agreement in point["agreements"]:
                end = agreement["valid_to"]
                if timestamp(agreement["valid_from"]) <= now and (
                    end is None or now < timestamp(end)
                ):
                    codes.append(agreement["tariff_code"])
    if len(codes) != 1:
        raise ValueError("Expected one active import agreement for OCTOPUS_MPAN")
    match = re.fullmatch(r"E-1R-(COSY-[A-Z0-9-]+)-([A-P])", codes[0])
    if not match:
        raise ValueError("Active electricity agreement is not a supported Cosy tariff")
    return match.groups()


def fixed_candidate(product):
    return (
        product["brand"] == "OCTOPUS_ENERGY"
        and product["direction"] == "IMPORT"
        and all(product[key] is False for key in (
            "is_variable", "is_business", "is_prepay", "is_restricted", "is_tracker"
        ))
        and bool(product["term"])
    )


def price(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid VAT-inclusive tariff price")
    return float(value)


def daily_rates(records, day):
    """Check every actual interval, then map the schedule onto London wall time."""
    start = utc_midnight(day)
    stop = utc_midnight(day + timedelta(days=1))
    step = timedelta(minutes=30)
    slots = [None] * 48
    periods = []
    for record in records:
        if record.get("payment_method") not in (None, "DIRECT_DEBIT"):
            continue
        left = max(start, timestamp(record["valid_from"]))
        right = min(stop, timestamp(record["valid_to"])) if record["valid_to"] else stop
        if left < right:
            periods.append((left, right, price(record["value_inc_vat"])))
    cursor = start
    for left, right, rate in sorted(periods):
        if left != cursor or (right - left) % step:
            raise ValueError("Tariff schedule has gaps, overlaps or misaligned prices")
        while cursor < right:
            local = cursor.astimezone(LONDON)
            index = local.hour * 2 + local.minute // 30
            if slots[index] not in (None, rate):
                raise ValueError("Ambiguous repeated hour in tariff schedule")
            slots[index] = rate
            cursor += step
    if cursor != stop:
        raise ValueError("Incomplete daily tariff schedule")
    # The spring clock change skips 01:00–02:00 within Cosy's overnight band.
    if slots[2:4] == [None, None] and slots[1] == slots[4]:
        slots[2:4] = [slots[1]] * 2
    if None in slots:
        raise ValueError("Cannot resolve missing London tariff hours")
    return tuple(slots)
