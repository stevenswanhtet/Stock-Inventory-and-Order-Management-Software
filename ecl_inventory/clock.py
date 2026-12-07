"""Dates and times for the whole app.

Timestamps are stored in UTC and shown in the PC's local time (Myanmar time on company PCs).
At sign-in the app compares this PC's clock with the database server's clock; if the PC is
off by more than a minute and a half, every date and time the app records is corrected, so a
PC with a wrong date cannot back-date or future-date invoices, payments or expiry checks.
"""
from __future__ import annotations

import datetime as dt

_skew = dt.timedelta(0)


def sync(session) -> dt.timedelta:
    """Read the server's time (PostgreSQL only) and remember how far this PC's clock is off."""
    global _skew
    if session.get_bind().dialect.name != "postgresql":
        _skew = dt.timedelta(0)
        return _skew
    from sqlalchemy import text
    server = session.execute(text("SELECT now() AT TIME ZONE 'UTC'")).scalar()
    skew = server - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    _skew = skew if abs(skew) > dt.timedelta(seconds=90) else dt.timedelta(0)
    return _skew


def skew() -> dt.timedelta:
    return _skew


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + _skew


def now_local() -> dt.datetime:
    return dt.datetime.now() + _skew


def today() -> dt.date:
    return now_local().date()


def to_local(value: dt.datetime | None) -> dt.datetime | None:
    """A stored (UTC) timestamp in this PC's local time."""
    if value is None:
        return None
    return value.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)
