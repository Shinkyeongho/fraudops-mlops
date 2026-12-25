"""How stored rows look in an answer. Scores are 0 to 100 here and 0 to 1 in the database."""

from backend.db.clock import iso_utc
from backend.db.operations import is_confirmed
from backend.db.states import PENDING


def points(risk_score):
    return float(risk_score * 100) if risk_score is not None else None


def serialize(transaction_id, snapshot, *, show_challenge=True, email_hint=None):
    prediction, decision, attempts, _ = snapshot
    return {
        "transaction_id": transaction_id,
        "risk_score": points(prediction.risk_score),
        "status": decision.response_status,
        "reason": decision.reason,
        "model_version": prediction.model_version if prediction.model_version != "unresolved" else None,
        "policy_version": decision.policy_version,
        "authentication": serialize_attempt(snapshot.authentication_method, attempts[-1], show_challenge, email_hint)
        if attempts else None,
    }


def serialize_attempt(method, attempt, show_challenge, email_hint):
    """Only the customer sees the id of an open challenge, because it is needed to answer it."""
    return {
        "method": method,
        "status": attempt.status,
        "attempt": attempt.attempt,
        "expires_at": iso_utc(attempt.expires_at),
        **({"challenge_id": attempt.challenge_id} if attempt.status == PENDING and show_challenge else {}),
        **({"email_hint": email_hint} if email_hint is not None else {}),
    }


def serialize_alert(alert):
    return {
        **alert,
        "risk_score": points(alert.risk_score),
        "created_at": iso_utc(alert.created_at),
        "read_at": iso_utc(alert.read_at),
    }


def serialize_review(row):
    confirmed = is_confirmed(row)
    return {
        "review_reasons": row.reasons if row is not None else [],
        "review_model_version": row.review_model_version if row is not None else None,
        "review_detected_at": iso_utc(row.detected_at) if row is not None else None,
        "label_status": "confirmed" if confirmed else "pending",
        "is_fraud": bool(row.is_fraud) if confirmed else None,
        "labeled_at": iso_utc(row.labeled_at) if confirmed else None,
    }
