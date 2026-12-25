from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete

from backend.admin.sessions import AdminSessions
from backend.db.payments import Store
from backend.db.tables import schema, score_policies
from backend.main import create_app
from backend.serving.scoring import DemoScorer


ORIGIN = "http://testserver"
LOGIN = {"username": "policy-admin", "password": "test-admin-password"}
CHANGE = {"expected_id": 1, "signal": 51, "auth": 66, "block": 81, "reason": "Demo validation"}


def pay(client, amount, key):
    return client.post("/transactions", headers={"Idempotency-Key": key, "X-API-Key": "test-pg"},
                       json={"amount": amount, "currency": "USD"})


def change(client, payload=CHANGE, key="a" * 32, origin=ORIGIN):
    return client.post("/admin/policy", json=payload, headers={"Idempotency-Key": key, "Origin": origin})


@pytest.fixture
def policy_clients(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAUDOPS_PG_KEY", "test-pg")
    monkeypatch.setenv("FRAUDOPS_PASS_DEMO_KEY", "test-pass")
    monkeypatch.setenv("FRAUDOPS_AUTH_METHOD", "PASS_MOCK")
    db_url = f"sqlite:///{(tmp_path / 'score-policies.sqlite').as_posix()}"
    first_engine = create_engine(db_url)
    second_engine = create_engine(db_url)
    schema.create_all(first_engine)
    admins = AdminSessions(**LOGIN, origins={ORIGIN}, secure_cookie=False)
    first = create_app(store=Store(first_engine), scorer=DemoScorer(), admin_sessions=admins)
    second = create_app(store=Store(second_engine), scorer=DemoScorer(), admin_sessions=admins)
    with TestClient(first) as client, TestClient(second) as other:
        yield client, other, first_engine


def test_initial_boundaries_update_and_restore_across_instances(policy_clients):
    client, other, _ = policy_clients
    assert client.post("/admin/login", json=LOGIN).status_code == 200
    for points, status, reason in [
        (50, "PROCEED", "LOW_RISK"), (51, "PROCEED", "RISK_SIGNAL"),
        (70, "PROCEED", "RISK_SIGNAL"), (71, "AUTH_REQUIRED", "PASS_REQUIRED"),
        (80, "AUTH_REQUIRED", "PASS_REQUIRED"), (81, "BLOCKED", "HIGH_RISK"),
    ]:
        row = pay(client, points, f"initial-{points}").json()
        assert (row["status"], row["reason"], row["policy_version"]) == (status, reason, "v1-51-71-81")

    original = pay(client, 66, "existing").json()
    pending = pay(client, 75, "authentication-in-progress").json()
    update = change(client)
    assert update.status_code == 200
    assert update.json()["policy_version"] == "v2-51-66-81"
    assert update.json()["changed_by"] == LOGIN["username"]
    assert change(client).json() == update.json()
    assert change(client, {**CHANGE, "reason": "Different"}).status_code == 409
    assert change(client, key="b" * 32).status_code == 409
    assert pay(other, 66, "existing").json() == original
    assert pay(other, 75, "authentication-in-progress").json() == pending
    verified = other.post(
        f"/demo/pass/{pending['transaction_id']}/{pending['authentication']['challenge_id']}",
        headers={"X-API-Key": "test-pass"}, json={"result": "verified"},
    ).json()
    assert (verified["transaction_id"], verified["status"], verified["policy_version"]) == (
        pending["transaction_id"], "PROCEED", "v1-51-71-81",
    )
    fresh = pay(other, 66, "new").json()
    assert (fresh["status"], fresh["policy_version"]) == ("AUTH_REQUIRED", "v2-51-66-81")

    restored = change(client, {**CHANGE, "expected_id": 2, "auth": 71}, key="c" * 32).json()
    assert restored["policy_version"] == "v3-51-71-81"
    assert pay(other, 66, "restored").json()["status"] == "PROCEED"
    snapshot = client.get("/admin/policy").json()
    assert snapshot["current"] == restored
    assert [row["id"] for row in snapshot["history"]] == [3, 2, 1]


def test_policy_requires_session_checks_origin_and_validates_payload(policy_clients):
    client, _, _ = policy_clients
    assert client.get("/admin/policy").status_code == 401
    assert change(client).status_code == 401
    assert client.post("/admin/login", json=LOGIN).status_code == 200
    assert change(client, origin="https://other.example").status_code == 403
    for invalid in [
        {"signal": 71, "auth": 71}, {"signal": 0}, {"block": 101},
        {"auth": "66"}, {"reason": "   "}, {"auth": 71},
    ]:
        assert change(client, {**CHANGE, **invalid}).status_code == 422
    assert len(client.get("/admin/policy").json()["history"]) == 1


def test_concurrent_changes_only_append_one_successor(policy_clients):
    client, other, _ = policy_clients
    assert client.post("/admin/login", json=LOGIN).status_code == 200
    assert other.post("/admin/login", json=LOGIN).status_code == 200
    simultaneous = Barrier(2)

    def submit(http, auth, key):
        simultaneous.wait(timeout=5)
        return change(http, {**CHANGE, "auth": auth}, key).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        one = workers.submit(submit, client, 66, "a" * 32)
        two = workers.submit(submit, other, 67, "b" * 32)
        assert sorted([one.result(), two.result()]) == [200, 409]
    assert len(client.get("/admin/policy").json()["history"]) == 2


def test_missing_policy_fails_new_checkout_and_readiness_without_rescoring_old_payment(policy_clients):
    client, _, engine = policy_clients
    existing = pay(client, 66, "existing").json()
    assert client.get("/health/ready").status_code == 200
    with engine.begin() as db:
        db.execute(delete(score_policies))
    assert client.get("/health/ready").status_code == 503
    assert pay(client, 66, "new").status_code == 503
    assert pay(client, 66, "existing").json() == existing
