"""Stored times are UTC without a zone, because MySQL DATETIME keeps none."""

from datetime import UTC, datetime


def utc_now():
    return datetime.now(UTC).replace(tzinfo=None)


def iso_utc(value):
    return value.replace(tzinfo=UTC).isoformat() if value is not None else None
