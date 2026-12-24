"""Timestamps with an explicit offset."""

import pandas as pd


def utc(value) -> pd.Timestamp:
    """Convert to UTC. A time without an offset is refused because its meaning would be a guess."""
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError('Provide a timestamp with an explicit UTC offset')
    return stamp.tz_convert('UTC')


def naive_utc(stamp: pd.Timestamp):
    """The datetime that MySQL DATETIME columns are compared with (they store UTC without an offset)."""
    return stamp.tz_localize(None).to_pydatetime()
