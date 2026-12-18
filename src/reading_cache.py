"""Local, per-meter cache of complete London days in UTC half-hour order."""

import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile

from periods import DateRange, utc_midnight

CACHE_ROOT = Path(__file__).resolve().parents[1] / ".octopus-cache"
DAY = timedelta(days=1)
STEP = timedelta(minutes=30)


def slots(day):
    return (utc_midnight(day + DAY) - utc_midnight(day)) // STEP


class ReadingCache:
    def __init__(self, mpan, serial):
        meter = hashlib.sha256(f"{mpan}\0{serial}".encode()).hexdigest()
        self.directory = CACHE_ROOT / meter

    def path(self, day):
        return self.directory / f"{day.isoformat()}.json"

    def read_day(self, day):
        try:
            values = json.loads(self.path(day).read_text())
            if not isinstance(values, list) or len(values) != slots(day):
                return None
            if any(type(v) not in (int, float) or not math.isfinite(v) or v < 0 for v in values):
                return None
        except (OSError, ValueError, OverflowError):
            return None
        start = utc_midnight(day)
        return [
            {"consumption": value,
             "interval_start": (start + i * STEP).isoformat(),
             "interval_end": (start + (i + 1) * STEP).isoformat()}
            for i, value in enumerate(values)
        ]

    def load(self, selected):
        """Combine adjacent misses into a single API request range."""
        records, gaps = [], []
        day = selected.start
        while day < selected.end:
            cached = self.read_day(day)
            if cached is not None:
                records.extend(cached)
            elif gaps and gaps[-1].end == day:
                gaps[-1] = DateRange(gaps[-1].start, day + DAY)
            else:
                gaps.append(DateRange(day, day + DAY))
            day += DAY
        return records, gaps

    def save(self, validated, gaps):
        """Only save sorted, validated, distinct intervals from fresh downloads."""
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        groups = validated.groupby("date")["consumption"].agg(list).to_dict()
        for gap in gaps:
            day = gap.start
            while day < gap.end:
                values = groups.get(day, [])
                target = self.path(day)
                if len(values) == slots(day):
                    with NamedTemporaryFile(dir=self.directory, mode="w", delete=False) as temp:
                        try:
                            json.dump(values, temp, allow_nan=False)
                            temp.close()
                            Path(temp.name).replace(target)
                        finally:
                            Path(temp.name).unlink(missing_ok=True)
                else:
                    # A refresh may reveal that a previously complete day has gaps.
                    target.unlink(missing_ok=True)
                day += DAY
