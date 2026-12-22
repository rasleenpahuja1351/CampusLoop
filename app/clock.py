"""Demo clock. The whole app reads time from here, so the 5-minute demo can jump
from 9:10 PM to 9:00 PM alerts, 9:15 deals and 10:15 closing without waiting."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.config import settings

IST = ZoneInfo(settings.timezone)


class Clock:
    def __init__(self):
        self.offset = timedelta(0)
        self.frozen: datetime | None = None

    def now(self) -> datetime:
        if self.frozen is not None:
            return self.frozen
        return datetime.now(IST) + self.offset

    def today(self) -> date:
        return self.now().date()

    def set(self, target: datetime, freeze: bool = False):
        if target.tzinfo is None:
            target = target.replace(tzinfo=IST)
        if freeze:
            self.frozen = target
        else:
            self.frozen = None
            self.offset = target - datetime.now(IST)

    def set_hhmm(self, hhmm: str, on: date | None = None, freeze: bool = False):
        h, m = map(int, hhmm.split(":"))
        self.set(datetime.combine(on or self.today(), time(h, m), IST), freeze)

    def advance(self, minutes: float):
        if self.frozen is not None:
            self.frozen += timedelta(minutes=minutes)
        else:
            self.offset += timedelta(minutes=minutes)

    def reset(self):
        self.offset, self.frozen = timedelta(0), None

    def state(self) -> dict:
        return {"now": self.now().isoformat(), "frozen": self.frozen is not None,
                "offset_minutes": round(self.offset.total_seconds() / 60, 1)}


clock = Clock()


def to_ist(dt: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes (stored as IST); Postgres returns aware ones."""
    if dt is None:
        return None
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def closing_dt(closes_at: str, on: date) -> datetime:
    """Closing time on the evening of `on`; times after midnight belong to the next day."""
    h, m = map(int, closes_at.split(":"))
    d = datetime.combine(on, time(h, m), IST)
    if h < 6:
        d += timedelta(days=1)
    return d


def evening_of(dt: datetime) -> date:
    """Business date: anything before 6 AM belongs to the previous evening."""
    return (dt - timedelta(days=1)).date() if dt.hour < 6 else dt.date()


def hm(dt, ampm: bool = True) -> str:
    """'9:05 PM' without strftime's %-I, which Windows does not support."""
    return f"{dt.hour % 12 or 12}:{dt.minute:02d}" + (f" {dt:%p}" if ampm else "")
