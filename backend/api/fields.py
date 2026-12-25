"""Request fields that several routes share."""

from typing import Annotated

from fastapi import Header, Path, Query
from pydantic import Field

KEY_PATTERN = r"^[0-9a-f]{32}$"
Key = Annotated[str, Field(pattern=KEY_PATTERN)]
PathKey = Annotated[str, Path(pattern=KEY_PATTERN)]
IdempotencyKey = Annotated[str, Header(pattern=KEY_PATTERN)]
PageSize = Annotated[int, Query(ge=1, le=100)]


def next_before_id(ids, limit):
    """Where the next page starts, or None after the last page."""
    return ids[-1] if len(ids) == limit else None
