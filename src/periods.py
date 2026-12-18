"""London calendar ranges shared by fetching, calculations, and reports."""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")


def utc_midnight(local_date):
    return datetime.combine(local_date, time.min, tzinfo=LONDON).astimezone(timezone.utc)


@dataclass(frozen=True)
class DateRange:
    start: date
    end: date  # Exclusive; only completed London days are selected by the CLI.
    partial: bool = False

    def __post_init__(self):
        if self.start >= self.end:
            raise ValueError("Start date must be before the exclusive end date")

    @property
    def days(self):
        return (self.end - self.start).days

    @property
    def granularity(self):
        return "daily" if self.days <= 31 else "monthly"

    @property
    def label(self):
        last = self.end - timedelta(days=1)
        return str(self.start) if self.start == last else f"{self.start} to {last}"


def parse_date(value):
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Dates must use YYYY-MM-DD")
    return date.fromisoformat(value)


def select_date_range(*, month=None, year=None, last_12_months=False,
                      start=None, end=None, today=None):
    """Resolve CLI selectors; custom end dates are inclusive."""
    today = today or datetime.now(LONDON).date()
    custom = start is not None or end is not None
    if sum((month is not None, year is not None, last_12_months, custom)) > 1:
        raise ValueError("Choose only one of --month, --year, --last-12-months, or --from/--to")
    try:
        if month is not None:
            if not re.fullmatch(r"\d{4}-\d{2}", month):
                raise ValueError("Month must use YYYY-MM")
            first = date.fromisoformat(f"{month}-01")
            stop = date(first.year + first.month // 12, first.month % 12 + 1, 1)
        elif year is not None:
            if not re.fullmatch(r"\d{4}", year):
                raise ValueError("Year must use YYYY")
            first, stop = date(int(year), 1, 1), date(int(year) + 1, 1, 1)
        elif last_12_months:
            stop = today.replace(day=1)
            first = stop.replace(year=stop.year - 1)
        elif custom:
            if start is None or end is None:
                raise ValueError("--from and --to must be supplied together")
            first, last = parse_date(start), parse_date(end)
            if first > last:
                raise ValueError("--from must be on or before --to")
            stop = last + timedelta(days=1)
        else:
            first, stop = today - timedelta(days=7), today
    except OverflowError as exc:
        raise ValueError("Date range is outside the supported calendar") from exc
    if first >= today:
        raise ValueError("Date range must include at least one completed day before today")
    return DateRange(first, min(stop, today), partial=stop > today)
