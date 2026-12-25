import json
from datetime import datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from backend.admin.airflow import AirflowClient
from backend.admin.retraining import DAG_PATH, RUNS_PATH
from backend.admin.sessions import AdminSessions
from backend.db.payments import Store
from backend.main import create_app
from backend.serving.scoring import DemoScorer


def test_admin_retraining_request_is_idempotent_and_reads_final_result(monkeypatch):
    key = "a" * 32
    headers = {"Idempotency-Key": key}
    body = {"selected_transaction_ids": [4, 4], "reason": " Confirmed review "}
    store = Store(create_engine("sqlite://"))
    confirmed = SimpleNamespace(is_fraud=1, labeled_at=datetime(2026, 12, 16), reasons=["NEW_CATEGORY"],
                                review_model_version="1", detected_at=None)
    monkeypatch.setattr("backend.api.retraining.review_details", lambda engine, ids: {4: confirmed})
    airflow = AirflowClient()
    monkeypatch.setattr(airflow, "token", lambda: "fixture-token")
    runs = {}
    paused = True
    final_value = {"state": "skipped", "reason": "skipped_insufficient_labels",
                   "missing": {"new_confirmed": 9999, "train_fraud": 299}}

    def request(path, *, token=None, body=None, allowed_status=()):
        assert token == "fixture-token"
        if path == DAG_PATH:
            return {"is_paused": paused}
        if path == RUNS_PATH:
            run_id = body["dag_run_id"]
            assert run_id not in runs
            assert body["logical_date"] is None and body["conf"]["candidate_model"] == "both"
            assert body["conf"]["service_request"]["selected_transaction_ids"] == [4]
            runs[run_id] = {"dag_run_id": run_id, "state": "queued", "conf": body["conf"]}
            return runs[run_id]
        if path.startswith(RUNS_PATH + "?"):
            return {"dag_runs": list(runs.values())}
        if path.endswith("/xcomEntries/return_value"):
            return {"value": final_value}
        return runs.get(path.rsplit("/", 1)[1])

    monkeypatch.setattr(airflow, "request", request)
    sessions = AdminSessions("tester", "fixture-password", origins={"http://testserver"}, secure_cookie=False)
    app = create_app(store=store, scorer=DemoScorer(), admin_sessions=sessions, airflow=airflow)
    path = "/admin/retraining/requests"
    with TestClient(app) as client:
        assert client.post(path, json=body, headers=headers).status_code == 401
        assert client.post("/admin/login", json={"username": "tester", "password": "fixture-password"}).status_code == 200
        assert client.post(path, json=body, headers={**headers, "Origin": "http://other.test"}).status_code == 403
        assert client.post(path, json={**body, "selected_transaction_ids": [5]}, headers=headers).status_code == 422
        assert client.post(path, json=body, headers=headers).status_code == 503
        paused = False
        first = client.post(path, json=body, headers=headers)
        assert first.status_code == 202
        assert first.json()["reason"] == "Confirmed review"
        assert client.post(path, json=body, headers=headers).json() == first.json()
        assert client.post(path, json={**body, "reason": "changed"}, headers=headers).status_code == 409
        assert client.get(path).json() == {"items": [first.json()]}
        assert client.get(path + "/..invalid").status_code == 422
        run_id = first.json()["dag_run_id"]
        assert "result" not in client.get(path + "/" + key).json()
        runs[run_id]["state"] = "success"
        skipped = client.get(path + "/" + key).json()
        assert skipped["result"]["state"] == "skipped"
        assert skipped["result"]["comparison"] is None

        comparison = {
            "selected": "lightgbm", "evaluation_rows": 58731, "evaluation_fraud": 2209,
            "reference": {"fraud_below_71_amount": "261764.340000"},
            "candidates": {"lightgbm": {"policy_counts": {"fraud_below_71_amount": None}}},
        }
        context = {"evaluation_start": "2026-12-01T00:00:00+00:00", "data_source": "mysql"}
        final_value = json.dumps({"state": "completed", "comparison": comparison, "comparison_context": context})
        completed = client.get(path + "/" + key).json()
        assert completed["dag_run_id"] == run_id
        assert completed["result"]["recommended_candidate"] == "lightgbm"
        assert "comparison" not in completed
        assert completed["result"]["comparison"] == comparison
        assert completed["result"]["comparison_context"] == context
