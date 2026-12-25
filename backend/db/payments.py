"""Payments with their decisions and authentication attempts."""

from datetime import timedelta
from secrets import token_bytes
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import insert, select, update
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.exc import IntegrityError

from backend.db.clock import utc_now
from backend.db.states import (
    AUTH_REQUIRED, AUTH_RETRY_AVAILABLE, BLOCKED, EMAIL_OTP, EXPIRED, PASS_MOCK, PASSKEY, PENDING, auth_reason,
)
from backend.db.tables import (
    challenges, decisions, email_payment_codes, passkey_transactions, predictions, transaction_review_signals,
    transactions,
)

AUTH_WINDOW = timedelta(minutes=3)
# The passkey_transactions table also records the owner of demo email payments.
EMAIL_DEMO_ACCOUNT = "fraudops-email-demo"


class TransactionMissing(Exception):
    pass


class TransactionConflict(Exception):
    pass


def account_method(account_id):
    """The authentication method that payments of this account use."""
    if account_id is None:
        return PASS_MOCK
    return EMAIL_OTP if account_id == EMAIL_DEMO_ACCOUNT else PASSKEY


class PaymentSnapshot(NamedTuple):
    prediction: RowMapping
    decision: RowMapping
    attempts: list[RowMapping]
    passkey: RowMapping | None

    @property
    def account_id(self):
        return self.passkey.account_id if self.passkey is not None else None

    @property
    def authentication_method(self):
        return account_method(self.account_id)


class Store:
    """Every change to a payment locks its row first, so that requests for one payment run one after another."""

    def __init__(self, engine, clock=None):
        self.engine = engine
        self.clock = clock or utc_now

    # ---------- read ----------
    def find(self, key, payload):
        with self.engine.connect() as db:
            row = db.execute(select(transactions).where(transactions.c.idempotency_key == key)).mappings().one_or_none()
            if row is None:
                return None
            if (row.amount, row.currency, row.model_features) != payload:
                raise TransactionConflict("Idempotency key already used for another request")
            return row.transaction_id

    def get(self, transaction_id, account_id=None, *, as_admin=False):
        with self.engine.begin() as db:
            self._expire(db, self._locked(db, transaction_id, account_id, as_admin=as_admin), self.clock())
            return self._snapshot(db, transaction_id)

    def _snapshot(self, db, transaction_id):
        prediction = db.execute(
            select(predictions).where(predictions.c.transaction_id == transaction_id)
            .order_by(predictions.c.prediction_id.desc()).limit(1)
        ).mappings().one_or_none()
        if prediction is None:
            raise TransactionMissing()
        decision = db.execute(
            select(decisions).where(decisions.c.prediction_id == prediction.prediction_id)
            .order_by(decisions.c.decision_id.desc()).limit(1)
        ).mappings().one()
        attempts = db.execute(
            select(challenges).where(challenges.c.prediction_id == prediction.prediction_id)
            .order_by(challenges.c.attempt)
        ).mappings().all()
        passkey = db.execute(
            select(passkey_transactions).where(passkey_transactions.c.transaction_id == transaction_id)
        ).mappings().one_or_none()
        return PaymentSnapshot(prediction, decision, attempts, passkey)

    def _locked(self, db, transaction_id, account_id=None, *, as_admin=False):
        row = db.execute(
            select(transactions.c.transaction_id)
            .where(transactions.c.transaction_id == transaction_id).with_for_update()
        ).one_or_none()
        if row is None:
            raise TransactionMissing()
        snapshot = self._snapshot(db, transaction_id)
        if not as_admin and snapshot.account_id != account_id:
            raise TransactionMissing()
        return snapshot

    # ---------- submit ----------
    def create(self, key, payload, score, status, reason, policy, account_id=None):
        """Save a payment with its first decision. A concurrent request with the same key gets the saved payment."""
        amount, currency, features = payload
        try:
            with self.engine.begin() as db:
                transaction_id = db.execute(insert(transactions).values(
                    idempotency_key=key, amount=amount, currency=currency, model_features=features,
                )).inserted_primary_key[0]
                prediction_id = db.execute(insert(predictions).values(
                    transaction_id=transaction_id, risk_score=score.value, model_version=score.version,
                    prediction_status=score.reason,
                )).inserted_primary_key[0]
                if score.review_reasons:
                    db.execute(insert(transaction_review_signals).values(
                        transaction_id=transaction_id, model_version=score.version,
                        reasons=list(score.review_reasons), detected_at=self.clock(),
                    ))
                self._decide(db, prediction_id, status, reason, policy)
                if account_id is not None:
                    needs_passkey = status == AUTH_REQUIRED and account_method(account_id) == PASSKEY
                    db.execute(insert(passkey_transactions).values(
                        transaction_id=transaction_id, account_id=account_id,
                        challenge=token_bytes(32) if needs_passkey else None,
                    ))
                if status == AUTH_REQUIRED:
                    self._issue(db, prediction_id, 1, self.clock() + AUTH_WINDOW)
                return transaction_id
        except IntegrityError:
            existing = self.find(key, payload)
            if existing is None:
                raise
            return existing

    def _decide(self, db, prediction_id, status, reason, policy):
        db.execute(insert(decisions).values(
            prediction_id=prediction_id, response_status=status, reason=reason, policy_version=policy,
            decided_at=self.clock(),
        ))

    def _decide_after_auth(self, db, snapshot, status, event):
        """Add a decision under the policy of the first one."""
        self._decide(db, snapshot.prediction.prediction_id, status,
                     auth_reason(snapshot.authentication_method, event), snapshot.decision.policy_version)

    # ---------- authenticate ----------
    def lock_payment_auth(self, db, transaction_id, account_id=None):
        """Lock the payment for the rest of the transaction and return its state after expiry."""
        snapshot = self._locked(db, transaction_id, account_id)
        self._expire(db, snapshot, self.clock())
        return self._snapshot(db, transaction_id)

    def retry(self, transaction_id, account_id=None):
        with self.engine.begin() as db:
            snapshot = self.lock_payment_auth(db, transaction_id, account_id)
            return self.retry_payment_auth(db, transaction_id, snapshot)

    def retry_payment_auth(self, db, transaction_id, snapshot):
        """Open the second and last attempt. It ends at most one window after the first attempt expired."""
        if snapshot.decision.response_status != AUTH_RETRY_AVAILABLE:
            return snapshot
        now = self.clock()
        expires_at = min(now + AUTH_WINDOW, snapshot.attempts[0].expires_at + AUTH_WINDOW)
        if expires_at <= now:
            self._expire(db, snapshot, now)
            return self._snapshot(db, transaction_id)
        self._issue(db, snapshot.prediction.prediction_id, 2, expires_at)
        if snapshot.authentication_method == PASSKEY:
            self._set_passkey_challenge(db, transaction_id, token_bytes(32))
        self._decide_after_auth(db, snapshot, AUTH_REQUIRED, "RETRY")
        return self._snapshot(db, transaction_id)

    def resolve_payment_auth(self, db, transaction_id, snapshot, result, status):
        """Close the open attempt with this result and give the payment its next status."""
        now = self.clock()
        latest = snapshot.attempts[-1]
        if latest.expires_at <= now:
            self._expire(db, snapshot, now)
        else:
            self._close(db, latest.challenge_id, result, now)
            if snapshot.authentication_method == PASSKEY:
                self._set_passkey_challenge(db, transaction_id, None)
            self._decide_after_auth(db, snapshot, status, result)
        return self._snapshot(db, transaction_id)

    def _issue(self, db, prediction_id, attempt, expires_at):
        db.execute(insert(challenges).values(
            challenge_id=uuid4().hex, prediction_id=prediction_id, attempt=attempt,
            status=PENDING, expires_at=expires_at,
        ))

    def _close(self, db, challenge_id, result, now):
        db.execute(update(challenges).where(challenges.c.challenge_id == challenge_id)
                   .values(status=result, resolved_at=now))

    def _set_passkey_challenge(self, db, transaction_id, challenge):
        db.execute(update(passkey_transactions).where(passkey_transactions.c.transaction_id == transaction_id)
                   .values(challenge=challenge))

    def _expire(self, db, snapshot, now):
        """Offer one retry when the first attempt runs out of time, and block the payment after that."""
        decision, attempts, method = snapshot.decision, snapshot.attempts, snapshot.authentication_method
        if not attempts or decision.response_status not in {AUTH_REQUIRED, AUTH_RETRY_AVAILABLE}:
            return
        latest = attempts[-1]
        if latest.expires_at > now:
            return
        if latest.status == PENDING:
            self._close(db, latest.challenge_id, EXPIRED, now)
        can_retry = len(attempts) == 1 and now < latest.expires_at + AUTH_WINDOW
        status = AUTH_RETRY_AVAILABLE if can_retry else BLOCKED
        if status == decision.response_status:
            return
        if status == BLOCKED and method == EMAIL_OTP:
            db.execute(update(email_payment_codes).where(email_payment_codes.c.challenge_id == latest.challenge_id)
                       .values(code_digest=None))
        self._decide_after_auth(db, snapshot, status, EXPIRED)
