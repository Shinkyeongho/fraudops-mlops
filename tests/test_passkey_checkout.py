import base64
import hashlib
import json
from datetime import datetime, timedelta

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.db.payments import Store
from backend.db.tables import schema
from backend.main import create_app
from backend.serving.scoring import DemoScorer

ORIGIN = "http://localhost:5173"
PG = {"X-API-Key": "pg-test"}
ACCOUNT = {"Authorization": "Bearer " + "d" * 40}


def as_base64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


class TestAuthenticator:
    __test__ = False

    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = b"fraudops-test-authenticator"
        self.counter = 0

    def _reply(self, response):
        credential_id = as_base64(self.credential_id)
        return {"id": credential_id, "rawId": credential_id, "type": "public-key", "response": response}

    def _client_data(self, options, kind, origin):
        return json.dumps({"type": kind, "challenge": options["public_key"]["challenge"],
                           "origin": origin, "crossOrigin": False}).encode()

    def registration(self, options, origin=ORIGIN):
        numbers = self.key.public_key().public_numbers()
        public_key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: numbers.x.to_bytes(32), -3: numbers.y.to_bytes(32)})
        rp_hash = hashlib.sha256(b"localhost").digest()
        # UP, UV and attested credential flags.
        authenticator_data = (rp_hash + b"\x45" + bytes(4) + bytes(16)
                              + len(self.credential_id).to_bytes(2) + self.credential_id + public_key)
        attestation = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": authenticator_data})
        return self._reply({
            "clientDataJSON": as_base64(self._client_data(options, "webauthn.create", origin)),
            "attestationObject": as_base64(attestation),
        })

    def assertion(self, options, *, user_verified=True):
        self.counter += 1
        rp_hash = hashlib.sha256(b"localhost").digest()
        flags = b"\x05" if user_verified else b"\x01"
        authenticator_data = rp_hash + flags + self.counter.to_bytes(4)
        client_data = self._client_data(options, "webauthn.get", ORIGIN)
        signature = self.key.sign(authenticator_data + hashlib.sha256(client_data).digest(), ec.ECDSA(hashes.SHA256()))
        return self._reply({
            "clientDataJSON": as_base64(client_data), "authenticatorData": as_base64(authenticator_data),
            "signature": as_base64(signature), "userHandle": None,
        })


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_AUTH_METHOD", "PASSKEY")
    monkeypatch.setenv("FRAUDOPS_PASSKEY_ORIGIN", ORIGIN)
    monkeypatch.setenv("FRAUDOPS_PASSKEY_DEMO_TOKEN", ACCOUNT["Authorization"].split()[1])
    monkeypatch.setenv("FRAUDOPS_PG_KEY", PG["X-API-Key"])
    monkeypatch.setenv("FRAUDOPS_PASS_DEMO_KEY", "mock-pass-test")
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "admin-test")
    now = [datetime(2026, 12, 11, 1)]
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    with TestClient(create_app(store=Store(engine, clock=lambda: now[0]), scorer=DemoScorer())) as http:
        yield http, now


def submit(http, amount, key):
    response = http.post("/transactions", headers={**ACCOUNT, **PG, "Idempotency-Key": key},
                         json={"amount": amount, "currency": "KRW"})
    assert response.status_code == 200
    return response.json()


def enroll(http, authenticator):
    url = "/passkeys/register"
    assert http.post(f"{url}/options").status_code == 401
    options = http.post(f"{url}/options", headers=ACCOUNT).json()
    assert options["public_key"]["authenticatorSelection"]["userVerification"] == "required"
    assert options["public_key"]["authenticatorSelection"]["residentKey"] == "required"
    wrong_origin = {"request_id": options["request_id"],
                    "credential": authenticator.registration(options, origin="https://example.com")}
    assert http.post(f"{url}/verify", headers=ACCOUNT, json=wrong_origin).status_code == 422
    request = {"request_id": options["request_id"], "credential": authenticator.registration(options)}
    assert http.post(f"{url}/verify", headers=ACCOUNT, json=request).json() == {"status": "REGISTERED"}
    assert http.post(f"{url}/verify", headers=ACCOUNT, json=request).status_code == 409


def options_for(http, payment):
    url = f"/transactions/{payment['transaction_id']}/passkey"
    response = http.post(f"{url}/options", headers={**ACCOUNT, **PG})
    assert response.status_code == 200
    options = response.json()
    assert options["public_key"]["userVerification"] == "required"
    return url, options


def test_passkey_releases_only_its_own_payment(client):
    http, _ = client
    authenticator = TestAuthenticator()
    payment = submit(http, 78, "first")
    assert (payment["status"], payment["authentication"]["method"]) == ("AUTH_REQUIRED", "PASSKEY")
    assert http.get(f"/transactions/{payment['transaction_id']}", headers=PG).status_code == 401
    assert http.post(f"/transactions/{payment['transaction_id']}/passkey/options",
                     headers={**ACCOUNT, **PG}).status_code == 409
    enroll(http, authenticator)
    url, options = options_for(http, payment)

    second = submit(http, 79, "second")
    other_url, other_options = options_for(http, second)
    wrong_assertion = {"challenge_id": other_options["challenge_id"],
                       "credential": authenticator.assertion(options)}
    assert http.post(other_url + "/verify", headers={**ACCOUNT, **PG}, json=wrong_assertion).status_code == 422
    no_user_verification = {"challenge_id": options["challenge_id"],
                            "credential": authenticator.assertion(options, user_verified=False)}
    assert http.post(url + "/verify", headers={**ACCOUNT, **PG}, json=no_user_verification).status_code == 422
    mock_url = f"/demo/pass/{payment['transaction_id']}/{options['challenge_id']}"
    assert http.post(mock_url, headers={"X-API-Key": "mock-pass-test"},
                     json={"result": "verified"}).status_code == 404

    signed = {"challenge_id": options["challenge_id"], "credential": authenticator.assertion(options)}
    result = http.post(url + "/verify", headers={**ACCOUNT, **PG}, json=signed).json()
    assert (result["status"], result["reason"], result["authentication"]["status"]) == (
        "PROCEED", "PASSKEY_VERIFIED", "VERIFIED",
    )
    assert submit(http, 78, "first") == result
    assert submit(http, 81, "blocked")["status"] == "BLOCKED"
    assert http.get(f"/transactions/{second['transaction_id']}",
                    headers={**ACCOUNT, **PG}).json()["status"] == "AUTH_REQUIRED"


def test_expired_passkey_payment_cannot_be_approved(client):
    http, now = client
    authenticator = TestAuthenticator()
    enroll(http, authenticator)
    payment = submit(http, 78, "expiring")
    url, first = options_for(http, payment)
    now[0] += timedelta(minutes=3)
    assert http.post(url + "/options", headers={**ACCOUNT, **PG}).status_code == 409
    retry = http.post(url + "/retry", headers={**ACCOUNT, **PG}).json()
    assert retry["authentication"]["attempt"] == 2
    _, second = options_for(http, retry)
    assert first["public_key"]["challenge"] != second["public_key"]["challenge"]
    stale = {"challenge_id": second["challenge_id"], "credential": authenticator.assertion(first)}
    assert http.post(url + "/verify", headers={**ACCOUNT, **PG}, json=stale).status_code == 422
    now[0] += timedelta(minutes=3)
    expired = {"challenge_id": second["challenge_id"], "credential": authenticator.assertion(second)}
    result = http.post(url + "/verify", headers={**ACCOUNT, **PG}, json=expired).json()
    assert (result["status"], result["reason"]) == ("BLOCKED", "PASSKEY_EXPIRED")
