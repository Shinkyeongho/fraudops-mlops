"""Retraining requests and the drift report, both answered by Airflow."""

from fastapi import APIRouter, HTTPException

from backend.admin import drift_report, retraining
from backend.api.fields import IdempotencyKey, PathKey
from backend.db.operations import is_confirmed, review_details


def retraining_routes(store, airflow, admin):
    router = APIRouter(prefix="/admin", dependencies=[admin])

    def require_confirmed(ids):
        reviews = review_details(store.engine, ids)
        if not all(is_confirmed(reviews.get(transaction_id)) for transaction_id in ids):
            raise HTTPException(422, "Select only confirmed transactions")

    @router.post("/retraining/requests", status_code=202)
    def request_retraining(payload: retraining.RetrainingRequest, idempotency_key: IdempotencyKey):
        return retraining.submit(airflow, idempotency_key, payload, require_confirmed)

    @router.get("/retraining/requests")
    def retraining_requests():
        return retraining.list_runs(airflow)

    @router.get("/retraining/requests/{key}")
    def retraining_request(key: PathKey):
        return retraining.get_run(airflow, key)

    @router.get("/monitoring/drift")
    def admin_drift_report():
        return drift_report.last_report(airflow)

    return router
