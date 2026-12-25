"""What administrators read: payment lists, review details, alerts and the daily dashboard."""

from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError

from backend.db.states import (
    AUTH_REQUIRED, AUTH_RETRY_AVAILABLE, BLOCKED, EMAIL_OTP, EXPIRED, FAILED, HELD, HIGH_RISK, PROCEED, REASON_PREFIX,
    RISK_SIGNAL, auth_reason,
)
from backend.db.tables import (
    alert_reads, decisions, fraud_labels, predictions, transaction_review_signals, transactions,
)

RISK_REASONS = (RISK_SIGNAL, *(auth_reason(method, "REQUIRED") for method in REASON_PREFIX), HIGH_RISK)
ALERT_REASONS = (HIGH_RISK, auth_reason(EMAIL_OTP, FAILED), auth_reason(EMAIL_OTP, EXPIRED))
HIGH_RISK_BLOCK = (decisions.c.response_status == BLOCKED) & (decisions.c.reason == HIGH_RISK)
TRANSACTION_ALERT = (decisions.c.response_status == BLOCKED) & decisions.c.reason.in_(ALERT_REASONS)


class AlertMissing(Exception):
    pass


# ---------- payments ----------
def list_ids(engine, limit, before_id, *, review_only=False):
    query = select(transactions.c.transaction_id).where(
        select(predictions.c.prediction_id)
        .where(predictions.c.transaction_id == transactions.c.transaction_id).exists()
    )
    if before_id is not None:
        query = query.where(transactions.c.transaction_id < before_id)
    if review_only:
        query = query.where(
            select(transaction_review_signals.c.transaction_id)
            .where(transaction_review_signals.c.transaction_id == transactions.c.transaction_id).exists()
        )
    with engine.connect() as db:
        return db.execute(query.order_by(transactions.c.transaction_id.desc()).limit(limit)).scalars().all()


def review_details(engine, transaction_ids):
    if not transaction_ids:
        return {}
    query = select(
        transactions.c.transaction_id, transaction_review_signals.c.reasons,
        transaction_review_signals.c.model_version.label("review_model_version"),
        transaction_review_signals.c.detected_at, fraud_labels.c.is_fraud, fraud_labels.c.labeled_at,
    ).select_from(
        transactions.outerjoin(transaction_review_signals).outerjoin(fraud_labels)
    ).where(transactions.c.transaction_id.in_(transaction_ids))
    with engine.connect() as db:
        return {row.transaction_id: row for row in db.execute(query).mappings()}


def is_confirmed(review):
    """Whether a person has confirmed the payment as fraud or normal."""
    return review is not None and review.is_fraud in (0, 1) and review.labeled_at is not None


# ---------- alerts ----------
def _alert_query():
    return (
        select(
            decisions.c.decision_id.label("alert_id"), predictions.c.transaction_id,
            predictions.c.risk_score, decisions.c.reason, decisions.c.response_status.label("status"),
            decisions.c.decided_at.label("created_at"), alert_reads.c.read_at,
        )
        .select_from(decisions.join(predictions).outerjoin(alert_reads))
        .where(TRANSACTION_ALERT)
    )


def list_alerts(engine, limit, before_id, unread_only):
    query = _alert_query()
    if unread_only:
        query = query.where(alert_reads.c.read_at.is_(None))
    if before_id is not None:
        query = query.where(decisions.c.decision_id < before_id)
    with engine.connect() as db:
        return db.execute(query.order_by(decisions.c.decision_id.desc()).limit(limit)).mappings().all()


def read_alert(engine, alert_id, now):
    query = _alert_query().where(decisions.c.decision_id == alert_id)
    try:
        with engine.begin() as db:
            alert = db.execute(query).mappings().one_or_none()
            if alert is None:
                raise AlertMissing()
            if alert.read_at is not None:
                return alert
            db.execute(insert(alert_reads).values(alert_id=alert_id, read_at=now))
            return db.execute(query).mappings().one()
    except IntegrityError:
        # Another request may have marked this alert as read after our SELECT.
        with engine.connect() as db:
            alert = db.execute(query).mappings().one_or_none()
        if alert is None or alert.read_at is None:
            raise
        return alert


# ---------- dashboard ----------
def dashboard(engine, start_utc, end_utc):
    decided = (decisions.c.decided_at >= start_utc) & (decisions.c.decided_at < end_utc)
    labeled = (fraud_labels.c.labeled_at >= start_utc) & (fraud_labels.c.labeled_at < end_utc)
    with engine.connect() as db:
        totals = dict(db.execute(_totals_query(decided, labeled)).mappings().one())
        statuses = {status: count for status, count in db.execute(_latest_status_query(decided))}
    totals["decision_counts"] = {
        PROCEED: statuses.get(PROCEED, 0),
        AUTH_REQUIRED: statuses.get(AUTH_REQUIRED, 0) + statuses.get(AUTH_RETRY_AVAILABLE, 0),
        BLOCKED: statuses.get(BLOCKED, 0),
        HELD: statuses.get(HELD, 0),
    }
    return totals


def _totals_query(decided, labeled):
    def payments(condition):
        return select(func.count(predictions.c.transaction_id.distinct())).select_from(
            decisions.join(predictions)
        ).where(decided, condition).scalar_subquery()

    confirmed = select(func.count(fraud_labels.c.labeled_at)).where(fraud_labels.c.is_fraud == 1, labeled)
    unread = select(func.count()).select_from(decisions.outerjoin(alert_reads)).where(
        TRANSACTION_ALERT, alert_reads.c.read_at.is_(None),
    )
    return select(
        payments(decisions.c.reason.in_(RISK_REASONS)).label("risk_detected_count"),
        confirmed.scalar_subquery().label("confirmed_fraud_count"),
        payments(HIGH_RISK_BLOCK).label("high_risk_blocked_count"),
        unread.scalar_subquery().label("unread_alert_count"),
    )


def _latest_status_query(decided):
    """Payments by the last status they reached in the period."""
    latest = select(func.max(decisions.c.decision_id).label("decision_id")).select_from(
        decisions.join(predictions)
    ).where(decided).group_by(predictions.c.transaction_id).subquery()
    return select(decisions.c.response_status, func.count()).select_from(
        decisions.join(latest, decisions.c.decision_id == latest.c.decision_id)
    ).group_by(decisions.c.response_status)
