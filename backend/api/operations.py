"""Payments, alerts and the dashboard for administrators."""

from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Query

from backend.api.fields import PageSize, next_before_id
from backend.api.responses import serialize, serialize_alert, serialize_review
from backend.db import operations

KST = timezone(timedelta(hours=9), name="KST")


def operation_routes(store, admin):
    router = APIRouter(prefix="/admin", dependencies=[admin])

    def payment(transaction_id):
        return serialize(transaction_id, store.get(transaction_id, as_admin=True), show_challenge=False)

    @router.get("/transactions")
    def list_transactions(limit: PageSize = 25, before_id: int | None = None, review_only: bool = False):
        ids = operations.list_ids(store.engine, limit, before_id, review_only=review_only)
        reviews = operations.review_details(store.engine, ids) if review_only else {}
        items = [
            {**payment(transaction_id), **(serialize_review(reviews.get(transaction_id)) if review_only else {})}
            for transaction_id in ids
        ]
        return {"items": items, "next_before_id": next_before_id(ids, limit)}

    @router.get("/transactions/{transaction_id}")
    def admin_transaction(transaction_id: int, include_review: bool = False):
        item = payment(transaction_id)
        if include_review:
            reviews = operations.review_details(store.engine, [transaction_id])
            item.update(serialize_review(reviews.get(transaction_id)))
        return item

    @router.get("/alerts")
    def admin_alerts(limit: PageSize = 25, before_id: int | None = None, unread_only: bool = True):
        alerts = operations.list_alerts(store.engine, limit, before_id, unread_only)
        return {"items": [serialize_alert(alert) for alert in alerts],
                "next_before_id": next_before_id([alert.alert_id for alert in alerts], limit)}

    @router.post("/alerts/{alert_id}/read")
    def read_admin_alert(alert_id: int):
        return serialize_alert(operations.read_alert(store.engine, alert_id, store.clock()))

    @router.get("/dashboard")
    def admin_dashboard(day: Annotated[date | None, Query(gt=date.min, lt=date.max)] = None):
        # One Korean calendar day. Stored times are UTC, so the period starts at 15:00 of the day before.
        if day is None:
            day = store.clock().replace(tzinfo=UTC).astimezone(KST).date()
        start_utc = datetime.combine(day, time.min, KST).astimezone(UTC).replace(tzinfo=None)
        return {
            "date": day.isoformat(),
            "timezone": "Asia/Seoul",
            **operations.dashboard(store.engine, start_utc, start_utc + timedelta(days=1)),
        }

    return router
