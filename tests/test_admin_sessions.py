from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.admin.sessions import AdminSessions, COOKIE_NAME
from backend.db.payments import Store
from backend.db.tables import schema
from backend.main import create_app
from backend.serving.scoring import DemoScorer, MLflowScorer


ORIGIN = "http://192.168.0.34:8000"
CREDENTIALS = {"username": "test-admin", "password": "fixture-password"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "legacy-test-key")
    monkeypatch.setenv("FRAUDOPS_AUTH_METHOD", "PASS_MOCK")
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    sessions = AdminSessions(CREDENTIALS["username"], CREDENTIALS["password"],
                             origins={ORIGIN}, secure_cookie=False)
    app = create_app(store=Store(engine), scorer=DemoScorer(), admin_sessions=sessions)
    with TestClient(app, base_url=ORIGIN) as http:
        yield http


def test_lan_login_unlocks_admin_routes_and_logout_revokes_cookie(client):
    assert client.get("/admin/me").status_code == 401
    assert client.get("/admin/dashboard", headers={"X-API-Key": "legacy-test-key"}).status_code == 401
    assert client.post("/admin/login", json={**CREDENTIALS, "password": "wrong"}).status_code == 401
    login = client.post("/admin/login", json=CREDENTIALS, headers={"Origin": ORIGIN})
    assert login.json() == {"username": CREDENTIALS["username"]}
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert client.get("/admin/me").json() == login.json()
    dashboard = client.get("/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.headers["cache-control"] == "no-store"
    cookie = client.cookies.get(COOKIE_NAME)
    assert client.post("/admin/logout", headers={"Origin": ORIGIN}).status_code == 204
    assert client.get("/admin/me", headers={"Cookie": f"{COOKIE_NAME}={cookie}"}).status_code == 401


def test_cross_origin_login_and_admin_mutations_are_denied(client):
    foreign = {"Origin": "http://untrusted.example"}
    assert client.post("/admin/login", json=CREDENTIALS, headers=foreign).status_code == 403
    assert client.post("/admin/login", json=CREDENTIALS).status_code == 200
    assert client.post("/admin/alerts/1/read", headers=foreign).status_code == 403
    assert client.post("/admin/logout", headers=foreign).status_code == 403
    assert client.get("/admin/me").status_code == 200


def test_current_model_reports_the_loaded_version_independently_of_the_registry(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "model-test-key")
    scorer = MLflowScorer("http://registry.test", ".")
    scorer.predictor = SimpleNamespace(
        model_version="1", fb=SimpleNamespace(feature_names=["amount"]),
        meta={"algorithm": "lightgbm", "valid_metrics": {"pr_auc": 0.67}},
    )
    versions = {"champion": "2", "challenger": "3"}

    class MissingAlias(Exception):
        error_code = "RESOURCE_DOES_NOT_EXIST"

    def registry_version(alias):
        if alias not in versions:
            raise MissingAlias(alias)
        return versions[alias]

    monkeypatch.setattr(scorer.registry, "version", registry_version)
    app = create_app(store=Store(create_engine("sqlite://")), scorer=scorer)
    headers = {"X-API-Key": "model-test-key"}
    path = "/admin/models/current"
    with TestClient(app) as http:
        assert http.get(path).status_code == 401
        first = http.get(path, headers=headers).json()
        assert first["registry_version"] == "2"
        assert first["challenger_version"] == "3"
        assert first["serving"]["version"] == "1"
        assert first["serving"]["feature_count"] == 1
        assert first["serving"]["validation_ap"] == 0.67
        assert first["serving"]["trained_at"] is None

        del versions["challenger"]
        missing = http.get(path, headers=headers).json()
        assert missing["challenger_version"] is None
        assert missing["registry_version"] == "2"
        assert missing["serving"] == first["serving"]

        def unavailable(_alias):
            raise ConnectionError("registry unavailable")

        monkeypatch.setattr(scorer.registry, "version", unavailable)
        second = http.get(path, headers=headers).json()
        assert second["registry_version"] is None
        assert second["challenger_version"] is None
        assert second["serving"] == first["serving"]


def test_model_load_publishes_only_a_verified_predictor(monkeypatch):
    from ml.serving.predictor import FraudPredictor

    scorer = MLflowScorer("http://registry.test", ".", pinned_version="2")
    verification = {"model_version": "2", "n_samples": 5, "max_abs_diff": 0.0}
    predictor = SimpleNamespace(
        meta={"algorithm": "lightgbm"},
        model=SimpleNamespace(feature_name_=["amount"]),
        fb=SimpleNamespace(feature_names=["amount"]),
        self_check=lambda: verification,
    )
    monkeypatch.setattr(FraudPredictor, "load", lambda *args, **kwargs: predictor)
    try:
        def invalid_samples():
            raise ValueError("Sample scores differ")

        monkeypatch.setattr(predictor, "self_check", invalid_samples)
        with pytest.raises(ValueError, match="Sample scores differ"):
            scorer.load()
        assert scorer.predictor is None

        monkeypatch.setattr(predictor, "self_check", lambda: verification)
        assert scorer.load() == verification
        assert scorer.predictor is predictor
    finally:
        scorer.close()
