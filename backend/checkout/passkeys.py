"""Payments confirmed with a passkey (WebAuthn)."""

import hashlib
import json
import os
import secrets
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError
from webauthn import (
    generate_authentication_options, generate_registration_options, options_to_json,
    verify_authentication_response, verify_registration_response,
)
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement,
    UserVerificationRequirement,
)

from backend.checkout.demo_account import DemoAccount
from backend.db.payments import AUTH_WINDOW
from backend.db.states import AUTH_REQUIRED, PASSKEY, PROCEED, VERIFIED, auth_reason
from backend.db.tables import passkey_credentials, passkey_registrations

DEMO_ACCOUNT = "fraudops-demo"


class Passkeys:
    name = PASSKEY
    email_hint = None
    ready_columns = ((passkey_credentials.c.credential_hash,), (passkey_registrations.c.request_id,))

    def __init__(self, store, origin, demo_token):
        url = urlsplit(origin)
        if (not url.hostname or url.username or url.password or url.path or url.query or url.fragment
                or (url.scheme != "https" and not (url.scheme == "http" and url.hostname == "localhost"))):
            raise ValueError("Use the HTTPS website origin or http://localhost for development")
        self.demo = DemoAccount.with_token(DEMO_ACCOUNT, demo_token, "FRAUDOPS_PASSKEY_DEMO_TOKEN")
        self.store = store
        self.origin = origin
        self.rp_id = url.hostname

    @classmethod
    def from_env(cls, store):
        return cls(store, os.getenv("FRAUDOPS_PASSKEY_ORIGIN", "http://localhost:5173"),
                   os.getenv("FRAUDOPS_PASSKEY_DEMO_TOKEN", ""))

    def account(self, authorization):
        return self.demo.require(authorization)

    def _descriptors(self, db, account_id):
        ids = db.execute(select(passkey_credentials.c.credential_id)
                         .where(passkey_credentials.c.account_id == account_id)).scalars()
        return [PublicKeyCredentialDescriptor(id=credential_id) for credential_id in ids]

    def registration_options(self, account_id):
        request_id, challenge = uuid4().hex, secrets.token_bytes(32)
        now = self.store.clock()
        with self.store.engine.begin() as db:
            db.execute(delete(passkey_registrations).where(passkey_registrations.c.expires_at <= now))
            db.execute(insert(passkey_registrations).values(
                request_id=request_id, account_id=account_id,
                challenge=challenge, expires_at=now + AUTH_WINDOW,
            ))
            options = generate_registration_options(
                rp_id=self.rp_id, rp_name="FraudOps", user_id=account_id.encode(), user_name=account_id,
                challenge=challenge, timeout=milliseconds(AUTH_WINDOW),
                exclude_credentials=self._descriptors(db, account_id),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    resident_key=ResidentKeyRequirement.REQUIRED,
                    user_verification=UserVerificationRequirement.REQUIRED,
                ),
            )
        return {"request_id": request_id, "public_key": json.loads(options_to_json(options))}

    def register(self, account_id, request_id, credential):
        registration = passkey_registrations.c
        try:
            with self.store.engine.begin() as db:
                request = db.execute(select(passkey_registrations).where(
                    registration.request_id == request_id, registration.account_id == account_id,
                ).with_for_update()).mappings().one_or_none()
                if request is None or request.expires_at <= self.store.clock():
                    raise HTTPException(409, "Passkey registration is expired or already completed")
                verified = verify_registration_response(
                    credential=credential, expected_challenge=request.challenge,
                    expected_rp_id=self.rp_id, expected_origin=self.origin, require_user_verification=True,
                )
                db.execute(insert(passkey_credentials).values(
                    credential_hash=credential_hash(verified.credential_id), account_id=account_id,
                    credential_id=verified.credential_id, public_key=verified.credential_public_key,
                    sign_count=verified.sign_count,
                ))
                db.execute(delete(passkey_registrations).where(registration.request_id == request_id))
        except (WebAuthnException, ValueError, TypeError) as error:
            raise HTTPException(422, "Invalid passkey registration") from error
        except IntegrityError as error:
            raise HTTPException(409, "Passkey is already registered") from error
        return {"status": "REGISTERED"}

    def payment_options(self, transaction_id, account_id):
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            active = snapshot.decision.response_status == AUTH_REQUIRED
            credentials = self._descriptors(db, account_id) if active else []
        # Raised after the transaction, because an expiry found above must be saved.
        if not active:
            raise HTTPException(409, "Transaction has no active passkey request")
        if not credentials:
            raise HTTPException(409, "Register a passkey before confirming this payment")
        latest = snapshot.attempts[-1]
        options = generate_authentication_options(
            rp_id=self.rp_id, challenge=snapshot.passkey.challenge,
            timeout=max(1, milliseconds(latest.expires_at - self.store.clock())),
            allow_credentials=credentials, user_verification=UserVerificationRequirement.REQUIRED,
        )
        return {"challenge_id": latest.challenge_id, "public_key": json.loads(options_to_json(options))}

    def verify_payment(self, transaction_id, account_id, challenge_id, credential):
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            if not snapshot.attempts or snapshot.attempts[-1].challenge_id != challenge_id:
                raise HTTPException(409, "Passkey request does not match this transaction")
            if snapshot.decision.response_status != AUTH_REQUIRED:
                return snapshot
            record, sign_count = self._verified_credential(db, account_id, snapshot.passkey.challenge, credential)
            snapshot = self.store.resolve_payment_auth(db, transaction_id, snapshot, VERIFIED, PROCEED)
            if snapshot.decision.reason == auth_reason(PASSKEY, VERIFIED):
                db.execute(update(passkey_credentials)
                           .where(passkey_credentials.c.credential_hash == record.credential_hash)
                           .values(sign_count=sign_count))
            return snapshot

    def _verified_credential(self, db, account_id, challenge, credential):
        """Return the stored credential that signed the challenge and its new use count, or answer 422."""
        try:
            reply = parse_authentication_credential_json(credential)
            if reply.response.user_handle is not None and reply.response.user_handle != account_id.encode():
                raise HTTPException(422, "Invalid passkey response")
            record = db.execute(select(passkey_credentials).where(
                passkey_credentials.c.credential_hash == credential_hash(reply.raw_id),
                passkey_credentials.c.account_id == account_id,
            ).with_for_update()).mappings().one_or_none()
            if record is None:
                raise HTTPException(422, "Invalid passkey response")
            verified = verify_authentication_response(
                credential=reply, expected_challenge=challenge,
                expected_rp_id=self.rp_id, expected_origin=self.origin,
                credential_public_key=record.public_key, credential_current_sign_count=record.sign_count,
                require_user_verification=True,
            )
        except (WebAuthnException, ValueError, TypeError) as error:
            raise HTTPException(422, "Invalid passkey response") from error
        return record, verified.new_sign_count


def credential_hash(credential_id):
    return hashlib.sha256(credential_id).hexdigest()


def milliseconds(duration):
    return int(duration.total_seconds() * 1000)
