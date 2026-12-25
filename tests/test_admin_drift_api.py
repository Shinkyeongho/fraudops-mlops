import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from backend.admin.airflow import AirflowClient
from backend.admin.drift_report import RUNS_PATH
from backend.db.payments import Store
from backend.main import create_app
from backend.serving.scoring import DemoScorer


@pytest.fixture
def endpoint(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "fixture-admin")
    airflow = AirflowClient()
    monkeypatch.setattr(airflow, "token", lambda: "fixture-token")
    app = create_app(store=Store(create_engine("sqlite://")), scorer=DemoScorer(), airflow=airflow)
    with TestClient(app) as client:
        yield client, airflow


URL = "/admin/monitoring/drift"
HEADERS = {"X-API-Key": "fixture-admin"}


def test_admin_drift_report_preserves_last_success_and_missing_labels(endpoint, monkeypatch):
    client, airflow = endpoint
    baseline = {"start": "2026-12-11T00:00:00Z", "end": "2026-12-15T00:00:00Z", "rows": 8}
    window = {"start": "2026-12-15T00:00:00Z", "end": "2026-12-19T00:00:00Z", "rows": 8}
    report = {
        "schema_version": 1, "model_version": "1", "baseline": baseline, "current": window,
        "distribution": [{"field": "risk_score", "method": "psi", "value": None, "threshold": None,
                          "state": "insufficient_data"}],
        "recall_trend": [{"window": window, "confirmed_rows": 0, "confirmed_fraud": 0,
                          "recall_at_71": None, "recall_at_81": None, "state": "label_pending"}],
    }
    def request(path, *, token, allowed_status):
        assert token == "fixture-token" and allowed_status == (404,)
        if path == RUNS_PATH + "?limit=10&order_by=-id":
            return {"dag_runs": [{"dag_run_id": "latest", "state": "failed"},
                                 {"dag_run_id": "scheduled__2026-12-17T00:00:00+00:00", "state": "success"}]}
        assert path == (RUNS_PATH + "/scheduled__2026-12-17T00%3A00%3A00%2B00%3A00"
                        "/taskInstances/finalize_result/xcomEntries/return_value")
        return {"value": json.dumps(report)}

    monkeypatch.setattr(airflow, "request", request)
    assert client.get(URL).status_code == 401
    response = client.get(URL, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"status": "available", "latest_run": {"dag_run_id": "latest", "state": "failed"},
                               "report_run_id": "scheduled__2026-12-17T00:00:00+00:00", "report": report}
    report["recall_trend"][0]["recall_at_71"] = 0
    assert client.get(URL, headers=HEADERS).status_code == 502
    report["recall_trend"][0].update(state="available", confirmed_rows=6, confirmed_fraud=4,
                                    recall_at_71=0.75, recall_at_81=0.5)
    measured = client.get(URL, headers=HEADERS).json()["report"]["recall_trend"][0]
    assert (measured["recall_at_71"], measured["recall_at_81"]) == (0.75, 0.5)


def test_drift_report_without_dag_returns_waiting(endpoint, monkeypatch):
    client, airflow = endpoint
    monkeypatch.setattr(airflow, "request", lambda *args, **kwargs: None)
    response = client.get(URL, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"status": "awaiting_result", "latest_run": None, "report_run_id": None, "report": None}
