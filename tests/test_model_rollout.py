from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.admin.sessions import AdminSessions
from backend.db.payments import Store
from backend.db.tables import schema
from backend.main import create_app
from backend.serving.deployment import Deployment, ReleaseError
from backend.serving.rollout import advance
from backend.serving.scoring import DemoScorer
from backend.serving.transitions import TransitionRequest, history, next_transition, record, submit


class ServingFixture:
    def __init__(self):
        self.live = "1"
        self.champion = "1"
        self.rolls = []
        self.fail_target = None
        self.reject_restore = False

    def request(self):
        return self.live

    def version(self, value):
        return value

    def verified(self, observed, target):
        return observed == target == self.live

    def roll(self, expected, target):
        assert self.live in (expected, target)
        if self.reject_restore and target == "1":
            raise ReleaseError("deployment_unavailable")
        self.rolls.append(target)
        self.live = target

    def wait(self, target):
        assert self.live == target
        if self.fail_target == target:
            raise ReleaseError("rollout_timeout")

    def get_model_version_by_alias(self, model, name):
        assert model == "fraud-model"
        return SimpleNamespace(version=self.champion if name == "champion" else "2",
                               status="READY", tags={"fraudops_run_key": "verified"})

    def set_registered_model_alias(self, model, name, version):
        assert model == "fraud-model" and name == "champion"
        assert self.live == version
        self.champion = version


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    return engine


def test_api_authenticates_and_records_an_idempotent_request(engine, monkeypatch):
    monkeypatch.setenv("FRAUDOPS_MODEL_ROLLOUT_ENABLED", "1")
    sessions = AdminSessions("operator", "fixture-password", origins={"http://testserver"}, secure_cookie=False)
    app = create_app(store=Store(engine), scorer=DemoScorer(), admin_sessions=sessions)
    path = "/admin/models/transitions"
    headers = {"Idempotency-Key": "a" * 32}
    body = {"action": "promote", "expected_version": "1", "target_version": "2", "reason": "검증 완료"}
    with TestClient(app) as client:
        assert client.post(path, headers=headers, json=body).status_code == 401
        assert client.post("/admin/login", json={"username": "operator", "password": "fixture-password"}).is_success
        assert client.post(path, headers={**headers, "Origin": "http://other.test"}, json=body).status_code == 403
        first = client.post(path, headers=headers, json=body)
        assert first.status_code == 202
        assert first.json()["requested_by"] == "operator"
        assert first.json()["state"] == "queued"
        assert client.post(path, headers=headers, json=body).json() == first.json()
        assert client.post(path, headers=headers, json={**body, "reason": "changed"}).status_code == 409
        assert client.get(path).json() == {"enabled": True, "items": [first.json()]}


def enqueue(engine, key="a", action="promote", current="1", target="2"):
    payload = TransitionRequest(action=action, expected_version=current, target_version=target, reason="verified")
    return submit(engine, key * 32, "operator", payload)


def test_worker_promotes_then_rolls_back_and_rejects_a_stale_request(engine):
    serving = ServingFixture()
    enqueue(engine)
    enqueue(engine, "b")
    with engine.connect() as db:
        advance(db, next_transition(db), serving, serving)
        assert serving.live == serving.champion == "2"
        advance(db, next_transition(db), serving, serving)
        assert history(db)[0]["state"] == "rejected"
    enqueue(engine, "c", "rollback", "2", None)
    with engine.connect() as db:
        advance(db, next_transition(db), serving, serving)
        result = history(db)[0]
        assert (result["previous_version"], result["target_version"], result["state"]) == ("2", "1", "applied")
        assert serving.live == serving.champion == "1"


def test_worker_resumes_restoration_before_other_requests(engine):
    serving = ServingFixture()
    serving.fail_target = "2"
    serving.reject_restore = True
    enqueue(engine)
    enqueue(engine, "b")
    with engine.connect() as db:
        with pytest.raises(ReleaseError, match="deployment_unavailable"):
            advance(db, next_transition(db), serving, serving)
        assert next_transition(db)["state"] == "restoring"
        assert serving.champion == "1"
    serving.reject_restore = False
    with engine.connect() as db:
        advance(db, next_transition(db), serving, serving)
        assert serving.live == "1"
        rows = {row["id"]: row for row in history(db)}
        assert rows["a" * 32]["state"] == "failed"
        assert rows["b" * 32]["state"] == "queued"


def test_worker_resumes_an_already_applied_registry_change(engine):
    serving = ServingFixture()
    serving.live = serving.champion = "2"
    enqueue(engine)
    with engine.connect() as db:
        record(db, "a" * 32, state="running", previous_version="1", target_version="2")
        advance(db, next_transition(db), serving, serving)
        assert history(db)[0]["state"] == "applied"


def test_deployment_requires_all_replicas_and_current_generation():
    data = {"metadata": {"generation": 2}, "spec": {"replicas": 2},
            "status": {"observedGeneration": 2, "replicas": 2, "availableReplicas": 2, "updatedReplicas": 1}}
    assert not Deployment.ready(data)
    data["status"]["updatedReplicas"] = 2
    assert Deployment.ready(data)
    data["status"]["replicas"] = 3
    assert not Deployment.ready(data)


def test_deployment_checks_the_version_on_every_ready_endpoint(monkeypatch):
    endpoints = {"subsets": [{"addresses": [{"ip": "10.0.0.1"}, {"ip": "10.0.0.2"}]}]}
    data = {"metadata": {"generation": 2}, "spec": {"replicas": 2},
            "status": {"observedGeneration": 2, "replicas": 2, "availableReplicas": 2, "updatedReplicas": 2}}
    deployment = object.__new__(Deployment)
    monkeypatch.setattr(deployment, "request", lambda **_: endpoints)
    versions = {"10.0.0.1": b'{"model_version": "2"}', "10.0.0.2": b'{"model_version": "1"}'}

    def connection(address, port, timeout):
        assert port == 8000
        return SimpleNamespace(request=lambda method, path: None, close=lambda: None,
                               getresponse=lambda: SimpleNamespace(status=200, read=lambda limit: versions[address]))

    monkeypatch.setattr("backend.serving.deployment.HTTPConnection", connection)
    assert not deployment.verified(data, "2")
    versions["10.0.0.2"] = versions["10.0.0.1"]
    assert deployment.verified(data, "2")
