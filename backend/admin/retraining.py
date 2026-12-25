"""Retraining runs that administrators request. Airflow keeps the requests; this API stores nothing."""

import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints

from backend.admin.airflow import dag_path, runs_path

LOGGER = logging.getLogger(__name__)
DAG_PATH = dag_path("fraudops_retraining")
RUNS_PATH = runs_path("fraudops_retraining")
REQUEST_PREFIX = "fraudops-review-"
MAX_SAFE_INTEGER = 9007199254740991  # the largest id JavaScript keeps exactly


class RetrainingRequest(BaseModel):
    selected_transaction_ids: Annotated[list[Annotated[int, Field(strict=True, gt=0, le=MAX_SAFE_INTEGER)]],
                                        Field(min_length=1, max_length=100)]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


def submit(airflow, key, payload, validate_selection):
    """Start a run, or return the run that this key already started."""
    token = airflow.token()
    run_id = REQUEST_PREFIX + key
    path = f"{RUNS_PATH}/{run_id}"
    selection = sorted(set(payload.selected_transaction_ids))
    details = {"request_id": run_id, "selected_transaction_ids": selection, "reason": payload.reason}
    run = airflow.request(path, token=token, allowed_status=(404,))
    if run is None:
        validate_selection(selection)
        if airflow.request(DAG_PATH, token=token).get("is_paused"):
            raise HTTPException(503, "Airflow retraining DAG is paused")
        request = {**details, "as_of_time": datetime.now(UTC).isoformat()}
        # 409: another request with this key started the run in the meantime.
        run = airflow.request(RUNS_PATH, token=token, allowed_status=(409,), body={
            "dag_run_id": run_id, "logical_date": None,
            "conf": {"service_request": request, "candidate_model": "both"},
        })
    if run is None:
        run = airflow.request(path, token=token)
    saved = _service_request(run)
    if any(saved.get(field) != value for field, value in details.items()):
        raise HTTPException(409, "Retraining request key already has a different payload")
    return _summary(run)


def list_runs(airflow):
    query = f"?limit=20&order_by=-id&run_id_pattern={REQUEST_PREFIX}%25"
    data = airflow.request(RUNS_PATH + query, token=airflow.token())
    return {"items": [_summary(run) for run in data["dag_runs"] if run["dag_run_id"].startswith(REQUEST_PREFIX)]}


def get_run(airflow, key):
    token = airflow.token()
    path = f"{RUNS_PATH}/{REQUEST_PREFIX}{key}"
    run = airflow.request(path, token=token, allowed_status=(404,))
    if run is None:
        raise HTTPException(404, "Retraining request not found")
    summary = _summary(run)
    if summary["state"] in {"success", "failed"}:
        try:
            value = airflow.final_result(path, token)
        except ValueError:
            LOGGER.warning("Airflow returned a non-JSON retraining result")
            value = None
        if isinstance(value, dict):
            summary["result"] = _result(value)
    return summary


def _service_request(run):
    return (run.get("conf") or {}).get("service_request") or {}


def _summary(run):
    request, run_id = _service_request(run), run["dag_run_id"]
    return {"key": run_id.removeprefix(REQUEST_PREFIX), "request_id": request.get("request_id"),
            "dag_run_id": run_id, "state": run["state"], "reason": request.get("reason"),
            "as_of_time": request.get("as_of_time")}


def _result(value):
    """The part of the DAG result that the screens show."""
    comparison = value.get("comparison")
    comparison = comparison if isinstance(comparison, dict) and comparison else None
    result = {
        "state": value.get("state"), "reason": value.get("reason"),
        "counts": value.get("counts"), "missing": value.get("missing"),
        "recommended_candidate": comparison.get("selected") if comparison else None,
        "comparison": comparison,
    }
    context = value.get("comparison_context")
    if comparison and isinstance(context, dict):
        result["comparison_context"] = context
    return result
