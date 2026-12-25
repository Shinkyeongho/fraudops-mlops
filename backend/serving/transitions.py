"""Durable administrator requests for promotion and rollback."""

from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from backend.db.clock import iso_utc, utc_now
from backend.db.tables import model_transitions as transitions

Version = Annotated[str, StringConstraints(pattern=r"^[1-9][0-9]{0,19}$")]
FINAL_STATES = {"applied", "failed", "rejected"}


class TransitionRequest(BaseModel):
    action: Literal["promote", "rollback"]
    expected_version: Version
    target_version: Version | None = None
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @model_validator(mode="after")
    def validate_target(self):
        if self.action == "promote" and (self.target_version is None or self.target_version == self.expected_version):
            raise ValueError("Select a different candidate version")
        if self.action == "rollback" and self.target_version is not None:
            raise ValueError("Rollback restores the previous successful version")
        return self


def history(db):
    rows = db.execute(select(transitions).order_by(transitions.c.requested_at.desc(), transitions.c.id.desc())
                      .limit(25)).mappings()
    return [serialize(row) for row in rows]


def serialize(row):
    return {**row, "requested_at": iso_utc(row.requested_at), "finished_at": iso_utc(row.finished_at)}


def submit(engine, key, actor, payload):
    fields = {"action": payload.action, "requested_by": actor, "reason": payload.reason,
              "expected_version": payload.expected_version, "requested_version": payload.target_version}
    try:
        with engine.begin() as db:
            db.execute(insert(transitions).values(id=key, state="queued", requested_at=utc_now(), **fields))
    except IntegrityError:
        # Concurrent retries can race on the primary key.
        pass
    with engine.connect() as db:
        row = db.execute(select(transitions).where(transitions.c.id == key)).mappings().one()
    if any(row[name] != value for name, value in fields.items()):
        raise HTTPException(409, "Transition key already has a different payload")
    return serialize(row)


def next_transition(db):
    """Unfinished work first, then the oldest request."""
    oldest = select(transitions).order_by(transitions.c.requested_at, transitions.c.id).limit(1)
    active = db.execute(oldest.where(transitions.c.state.in_(("running", "restoring")))).mappings().first()
    return active or db.execute(oldest.where(transitions.c.state == "queued")).mappings().first()


def previous_version(db, current):
    row = db.execute(select(transitions).where(transitions.c.state == "applied")
                     .order_by(transitions.c.finished_at.desc(), transitions.c.id.desc()).limit(1)).mappings().first()
    return row["previous_version"] if row and row["target_version"] == current else None


def record(db, key, **fields):
    if fields.get("state") in FINAL_STATES:
        fields["finished_at"] = utc_now()
    db.execute(update(transitions).where(transitions.c.id == key).values(**fields))
    db.commit()
