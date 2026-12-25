"""The score thresholds of each period. Changing them adds a row, so every payment can name its policy."""

from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from backend.db.clock import iso_utc
from backend.db.tables import score_policies

PolicyScore = Annotated[int, Field(strict=True, ge=1, le=100)]


class PolicyChange(BaseModel):
    expected_id: Annotated[int, Field(strict=True, ge=1)]
    signal: PolicyScore
    auth: PolicyScore
    block: PolicyScore
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @model_validator(mode="after")
    def validate_order(self):
        if not self.signal < self.auth < self.block:
            raise ValueError("Thresholds must satisfy signal < auth < block")
        return self


def latest_policies(limit):
    return select(score_policies).order_by(score_policies.c.id.desc()).limit(limit)


def policy_version(policy):
    return f"v{policy.id}-{policy.signal}-{policy.auth}-{policy.block}"


def serialize_policy(policy):
    return {
        "id": policy.id,
        "policy_version": policy_version(policy),
        "signal": policy.signal,
        "auth": policy.auth,
        "block": policy.block,
        "changed_by": policy.changed_by,
        "reason": policy.reason,
        "created_at": iso_utc(policy.created_at),
    }


def policy_history(engine):
    with engine.connect() as db:
        rows = db.execute(latest_policies(25)).mappings().all()
    if not rows:
        raise HTTPException(503, "Score policy is unavailable")
    history = [serialize_policy(row) for row in rows]
    return {"current": history[0], "history": history}


def require_current_policy(db):
    policy = db.execute(latest_policies(1)).mappings().one_or_none()
    if policy is None:
        raise HTTPException(503, "Score policy is unavailable")
    return policy


def change_policy(store, key, actor, change):
    """Append a policy. Repeating the same request returns the policy it created."""
    values = {**change.model_dump(exclude={"expected_id"}), "previous_id": change.expected_id, "changed_by": actor}
    with store.engine.connect() as db:
        saved = _saved_change(db, key, values)
        if saved is not None:
            return serialize_policy(saved)
        current = require_current_policy(db)
        if current.id != change.expected_id:
            raise HTTPException(409, "Score policy has changed")
        if all(current[field] == values[field] for field in ("signal", "auth", "block")):
            raise HTTPException(422, "Thresholds match the current policy")

    try:
        with store.engine.begin() as db:
            db.execute(insert(score_policies).values(**values, request_key=key, created_at=store.clock()))
            return serialize_policy(_by_key(db, key).one())
    except IntegrityError:
        # The unique predecessor also protects appends from different FastAPI instances.
        with store.engine.connect() as db:
            saved = _saved_change(db, key, values)
            if saved is not None:
                return serialize_policy(saved)
            if require_current_policy(db).id != change.expected_id:
                raise HTTPException(409, "Score policy has changed") from None
        raise


def _by_key(db, key):
    return db.execute(select(score_policies).where(score_policies.c.request_key == key)).mappings()


def _saved_change(db, key, values):
    saved = _by_key(db, key).one_or_none()
    if saved is not None and any(saved[field] != value for field, value in values.items()):
        raise HTTPException(409, "Idempotency key already has a different policy change")
    return saved
