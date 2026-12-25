from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from backend.checkout.email_otp import EmailOTP
from backend.db.payments import Store
from backend.db.tables import email_payment_codes, schema
from backend.main import create_app
from backend.serving.scoring import DemoScorer

HEADERS = {"X-API-Key": "test-pg", "Authorization": "Bearer " + "t" * 40}
ADMIN_HEADERS = {"X-API-Key": "admin-test"}


@pytest.fixture
def checkout(monkeypatch):
    for setting, value in {
        "FRAUDOPS_AUTH_METHOD": "EMAIL_OTP",
        "FRAUDOPS_PG_KEY": HEADERS["X-API-Key"],
        "FRAUDOPS_PASS_DEMO_KEY": "mock-pass-test",
        "FRAUDOPS_ADMIN_KEY": "admin-test",
        "FRAUDOPS_EMAIL_DEMO_TOKEN": HEADERS["Authorization"].split()[1],
        "FRAUDOPS_EMAIL_DEMO_ADDRESS": "checkout@example.test",
        "FRAUDOPS_SMTP_FROM": "sender@example.test",
        "FRAUDOPS_SMTP_HOST": "smtp.example.test",
        "FRAUDOPS_SMTP_USER": "test",
        "FRAUDOPS_SMTP_PASSWORD": "test",
    }.items():
        monkeypatch.setenv(setting, value)
    now = [datetime(2026, 12, 15)]
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    with patch.object(EmailOTP, "_deliver", autospec=True) as deliver:
        with TestClient(create_app(store=Store(engine, clock=lambda: now[0]), scorer=DemoScorer())) as client:
            yield client, now, deliver, engine


def pay(client, key, amount=75):
    response = client.post("/transactions", headers={**HEADERS, "Idempotency-Key": key},
                           json={"amount": amount, "currency": "USD"})
    assert response.status_code == 200
    transaction = response.json()
    return transaction, f"/transactions/{transaction['transaction_id']}"


def verify(client, route, challenge_id, code):
    return client.post(route + "/email/verify", headers=HEADERS, json={"challenge_id": challenge_id, "code": code})


def test_code_approves_only_its_payment(checkout):
    client, _, deliver, engine = checkout
    payment, route = pay(client, "checkout")
    other, other_route = pay(client, "other")
    assert payment["status"] == "AUTH_REQUIRED"
    assert payment["authentication"]["method"] == "EMAIL_OTP"
    assert payment["authentication"]["email_hint"] == "c***@example.test"
    challenge_id = payment["authentication"]["challenge_id"]
    assert client.get(route, headers={"X-API-Key": "test-pg"}).status_code == 401
    assert client.post(route + "/email/send", headers={"X-API-Key": "test-pg"}).status_code == 401
    assert verify(client, route, challenge_id, "123456").status_code == 409
    mock = client.post(f"/demo/pass/{payment['transaction_id']}/{challenge_id}",
                       headers={"X-API-Key": "mock-pass-test"}, json={"result": "verified"})
    assert mock.status_code == 404
    for _ in range(2):
        assert client.post(route + "/email/send", headers=HEADERS).json()["status"] == "AUTH_REQUIRED"
    assert deliver.call_count == 1
    _, transaction_id, code = deliver.call_args.args
    assert transaction_id == payment["transaction_id"]
    with engine.connect() as db:
        assert len(db.scalar(select(email_payment_codes.c.code_digest))) == 32
    assert verify(client, other_route, challenge_id, code).status_code == 409
    assert client.get(other_route, headers=HEADERS).json()["status"] == other["status"]
    result = verify(client, route, challenge_id, code).json()
    assert result["transaction_id"] == transaction_id
    assert result["status"] == "PROCEED"
    assert result["authentication"]["status"] == "VERIFIED"
    assert "challenge_id" not in result["authentication"]
    dashboard = client.get("/admin/dashboard?day=2026-12-15", headers=ADMIN_HEADERS).json()
    assert dashboard["decision_counts"] == {"PROCEED": 1, "AUTH_REQUIRED": 1, "BLOCKED": 0, "HELD": 0}
    previous = client.get("/admin/dashboard?day=2026-12-14", headers=ADMIN_HEADERS).json()
    assert previous["decision_counts"] == dict.fromkeys(dashboard["decision_counts"], 0)
    with engine.connect() as db:
        assert db.scalar(select(email_payment_codes.c.code_digest)) is None


def test_wrong_codes_are_limited_and_payment_stays_blocked(checkout):
    client, _, deliver, _ = checkout
    payment, route = pay(client, "wrong-codes")
    challenge_id = payment["authentication"]["challenge_id"]
    client.post(route + "/email/send", headers=HEADERS)
    code = deliver.call_args.args[-1]
    wrong_code = f"{(int(code) + 1) % 1_000_000:06d}"
    for remaining in (4, 3, 2, 1):
        response = verify(client, route, challenge_id, wrong_code)
        assert response.status_code == 422
        assert response.json()["detail"]["attempts_remaining"] == remaining
    assert client.get("/admin/alerts", headers=ADMIN_HEADERS).json()["items"] == []
    assert verify(client, route, challenge_id, wrong_code).json()["status"] == "BLOCKED"
    assert verify(client, route, challenge_id, code).json()["status"] == "BLOCKED"
    high_risk, _ = pay(client, "high-risk", 81)

    alerts = client.get("/admin/alerts", headers=ADMIN_HEADERS).json()["items"]
    assert [(alert["transaction_id"], alert["reason"]) for alert in alerts] == [
        (high_risk["transaction_id"], "HIGH_RISK"), (payment["transaction_id"], "EMAIL_OTP_FAILED"),
    ]
    dashboard = client.get("/admin/dashboard", headers=ADMIN_HEADERS).json()
    assert dashboard["high_risk_blocked_count"] == 1
    assert dashboard["unread_alert_count"] == 2
    assert dashboard["decision_counts"] == {"PROCEED": 0, "AUTH_REQUIRED": 0, "BLOCKED": 2, "HELD": 0}
    read = client.post(f"/admin/alerts/{alerts[1]['alert_id']}/read", headers=ADMIN_HEADERS)
    assert read.status_code == 200
    assert read.json()["reason"] == "EMAIL_OTP_FAILED"
    assert read.json()["read_at"] is not None
    dashboard = client.get("/admin/dashboard", headers=ADMIN_HEADERS).json()
    assert dashboard["high_risk_blocked_count"] == 1
    assert dashboard["unread_alert_count"] == 1


def test_expired_code_can_be_resent_once(checkout):
    client, now, deliver, _ = checkout
    payment, route = pay(client, "retry")
    client.post(route + "/email/send", headers=HEADERS)
    first_code = deliver.call_args.args[-1]
    first_id = payment["authentication"]["challenge_id"]
    client.post(route + "/email/retry", headers=HEADERS)
    assert deliver.call_count == 1
    now[0] += timedelta(minutes=3)
    assert verify(client, route, first_id, first_code).json()["status"] == "AUTH_RETRY_AVAILABLE"
    dashboard = client.get("/admin/dashboard", headers=ADMIN_HEADERS).json()
    assert dashboard["decision_counts"]["AUTH_REQUIRED"] == 1
    assert client.get("/admin/alerts", headers=ADMIN_HEADERS).json()["items"] == []
    with patch("backend.checkout.email_otp.secrets.randbelow", side_effect=[int(first_code), (int(first_code) + 1) % 1_000_000]):
        resent = client.post(route + "/email/retry", headers=HEADERS).json()
    assert resent["authentication"]["attempt"] == 2
    second_id = resent["authentication"]["challenge_id"]
    assert second_id != first_id
    assert deliver.call_args.args[-1] != first_code
    assert verify(client, route, second_id, first_code).status_code == 422
    now[0] += timedelta(minutes=3)
    assert client.post(route + "/email/retry", headers=HEADERS).json()["status"] == "BLOCKED"
    assert deliver.call_count == 2
    alerts = client.get("/admin/alerts", headers=ADMIN_HEADERS).json()["items"]
    assert [(alert["transaction_id"], alert["reason"], alert["status"]) for alert in alerts] == [
        (payment["transaction_id"], "EMAIL_OTP_EXPIRED", "BLOCKED"),
    ]
    dashboard = client.get("/admin/dashboard", headers=ADMIN_HEADERS).json()
    assert dashboard["high_risk_blocked_count"] == 0
    assert dashboard["unread_alert_count"] == 1


def test_delivery_failure_can_be_retried_without_using_an_attempt(checkout):
    client, _, deliver, _ = checkout
    _, route = pay(client, "smtp-failure")
    deliver.side_effect = OSError("test SMTP failure")
    assert client.post(route + "/email/send", headers=HEADERS).status_code == 503
    deliver.side_effect = None
    result = client.post(route + "/email/send", headers=HEADERS).json()
    assert result["authentication"]["attempt"] == 1
    assert result["status"] == "AUTH_REQUIRED"
    assert deliver.call_count == 2


def test_blocked_payment_does_not_send_email(checkout):
    client, _, deliver, _ = checkout
    transaction, route = pay(client, "blocked", 81)
    assert transaction["status"] == "BLOCKED"
    assert client.post(route + "/email/send", headers=HEADERS).json()["status"] == "BLOCKED"
    deliver.assert_not_called()
