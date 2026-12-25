from decimal import Decimal
from types import SimpleNamespace

import pandas as pd
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert
from sqlalchemy.pool import StaticPool

from backend.db.payments import Store
from backend.db.tables import fraud_labels, schema
from backend.main import create_app
from backend.serving.review_signals import new_category_reasons
from backend.serving.scoring import Score


def test_review_checks_only_configured_values_from_normalized_model_input():
    builder = SimpleNamespace(
        cat_maps={"id_31": {"known": 0}, "DeviceInfo": {"known-device": 0}, "id_33": {"1920x1080": 0}},
        freq_maps={"card1": {3154: 0.01}},
    )
    frame = pd.DataFrame({
        "id_31": ["new-browser"], "DeviceInfo": [None], "id_33": [""],
        "id_30": ["unmapped"], "card1": [3154], "uid": ["new-customer"],
    })
    assert new_category_reasons(frame, builder) == ("NEW_CATEGORY:id_31=new-browser",)


def test_review_is_separate_from_decision_and_available_only_for_admin(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "admin-test")
    monkeypatch.setenv("FRAUDOPS_PG_KEY", "pg-test")
    monkeypatch.setenv("FRAUDOPS_AUTH_METHOD", "PASS_MOCK")
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    store = Store(engine)

    class Scorer:
        def score(self, amount, features, *, currency):
            reasons = ("NEW_CATEGORY:id_31=fixture",) if features else ()
            return Score(Decimal("0.4"), "1", "SCORED", reasons)

    with TestClient(create_app(store=store, scorer=Scorer())) as client:
        payment = {"amount": 50, "currency": "USD", "features": {"id_31": "fixture"}}
        headers = {"X-API-Key": "pg-test", "Idempotency-Key": "review-1"}
        result = client.post("/transactions", json=payment, headers=headers).json()
        assert result["status"] == "PROCEED"
        assert result["reason"] == "LOW_RISK"
        assert "review_reasons" not in result
        assert client.post("/transactions", json=payment, headers=headers).json() == result
        client.post("/transactions", json={**payment, "features": {}},
                    headers={**headers, "Idempotency-Key": "review-2"}).raise_for_status()

        tx_id = result["transaction_id"]
        admin = {"X-API-Key": "admin-test"}
        assert client.get("/admin/transactions?review_only=true").status_code == 401
        items = client.get("/admin/transactions?review_only=true", headers=admin).json()["items"]
        assert [item["transaction_id"] for item in items] == [tx_id]
        assert items[0]["review_reasons"] == ["NEW_CATEGORY:id_31=fixture"]
        assert items[0]["review_model_version"] == "1"
        assert items[0]["label_status"] == "pending"
        assert items[0]["is_fraud"] is None

        with engine.begin() as db:
            db.execute(insert(fraud_labels).values(transaction_id=tx_id, is_fraud=0, labeled_at=store.clock()))
        detail = client.get(f"/admin/transactions/{tx_id}?include_review=true", headers=admin).json()
        assert detail["label_status"] == "confirmed"
        assert detail["is_fraud"] is False
        assert detail["labeled_at"].endswith("+00:00")
