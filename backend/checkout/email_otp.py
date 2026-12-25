"""Email one-time codes. Only a keyed digest of the code is stored, and it is erased once it cannot be used."""

import hmac
import logging
import os
import secrets
from email.headerregistry import Address

from fastapi import HTTPException
from sqlalchemy import insert, select, update

from backend.checkout.demo_account import DemoAccount
from backend.db.payments import EMAIL_DEMO_ACCOUNT
from backend.db.states import AUTH_REQUIRED, AUTH_RETRY_AVAILABLE, BLOCKED, EMAIL_OTP, FAILED, PROCEED, VERIFIED
from backend.db.tables import email_payment_codes
from backend.smtp_mail import send_mail

LOGGER = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


class EmailOTP:
    name = EMAIL_OTP
    ready_columns = ((email_payment_codes.c.challenge_id,),)

    def __init__(self, store):
        self.store = store
        self.demo = DemoAccount.with_token(
            EMAIL_DEMO_ACCOUNT, os.environ.get("FRAUDOPS_EMAIL_DEMO_TOKEN", ""), "FRAUDOPS_EMAIL_DEMO_TOKEN")
        self.recipient = Address(addr_spec=os.environ["FRAUDOPS_EMAIL_DEMO_ADDRESS"])
        if not (self.recipient.username and self.recipient.domain and self.recipient.addr_spec.isascii()):
            raise ValueError("Set a valid ASCII email address for the demo account")

    @property
    def email_hint(self):
        return f"{self.recipient.username[0]}***@{self.recipient.domain}"

    def account(self, authorization):
        return self.demo.require(authorization)

    def _digest(self, challenge_id, code):
        return hmac.digest(self.demo.token, f"email-payment:{challenge_id}:{code}".encode(), "sha256")

    def _deliver(self, transaction_id, code):
        send_mail(to=self.recipient.addr_spec, subject="FraudOps 결제 인증번호",
                  body=f"거래 {transaction_id}의 인증번호는 {code}입니다. 결제 화면의 남은 시간 안에 입력하세요.")

    def send(self, transaction_id, account_id, *, retry=False):
        """Send one code per attempt. A failed delivery rolls everything back, so the customer can ask again."""
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            if retry:
                if snapshot.decision.response_status != AUTH_RETRY_AVAILABLE:
                    return snapshot
                snapshot = self.store.retry_payment_auth(db, transaction_id, snapshot)
            if snapshot.decision.response_status != AUTH_REQUIRED:
                return snapshot
            code = self._issue_code(db, snapshot)
            if code is None:
                return snapshot
            try:
                self._deliver(transaction_id, code)
            except OSError as error:
                LOGGER.warning("email_otp_delivery_failed transaction_id=%s error_type=%s",
                               transaction_id, type(error).__name__)
                raise HTTPException(503, "Email delivery unavailable") from error
            return self.store.lock_payment_auth(db, transaction_id, account_id)

    def _issue_code(self, db, snapshot):
        """Store a new code for the open attempt. Return None if the attempt already has one."""
        records = email_payment_codes.c
        first_id, challenge_id = snapshot.attempts[0].challenge_id, snapshot.attempts[-1].challenge_id
        if db.scalar(select(records.challenge_id).where(records.challenge_id == challenge_id)) is not None:
            return None
        first_digest = db.scalar(select(records.code_digest).where(records.challenge_id == first_id))
        code = new_code()
        while first_digest is not None and hmac.compare_digest(first_digest, self._digest(first_id, code)):
            code = new_code()
        db.execute(insert(email_payment_codes).values(
            challenge_id=challenge_id, code_digest=self._digest(challenge_id, code), failed_attempts=0,
        ))
        if first_id != challenge_id:
            update_code(db, first_id, code_digest=None)
        return code

    def verify(self, transaction_id, account_id, challenge_id, code):
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            if not snapshot.attempts or snapshot.attempts[-1].challenge_id != challenge_id:
                raise HTTPException(409, "Email challenge does not match this transaction")
            if snapshot.decision.response_status != AUTH_REQUIRED:
                return snapshot
            record = db.execute(select(email_payment_codes).where(
                email_payment_codes.c.challenge_id == challenge_id)).mappings().one_or_none()
            if record is None or record.code_digest is None:
                raise HTTPException(409, "Send the email code first")
            verified = hmac.compare_digest(record.code_digest, self._digest(challenge_id, code))
            failed_attempts = record.failed_attempts + int(not verified)
            if verified or failed_attempts >= MAX_ATTEMPTS:
                result, status = (VERIFIED, PROCEED) if verified else (FAILED, BLOCKED)
                snapshot = self.store.resolve_payment_auth(db, transaction_id, snapshot, result, status)
                update_code(db, challenge_id, code_digest=None, failed_attempts=failed_attempts)
                return snapshot
            update_code(db, challenge_id, failed_attempts=failed_attempts)
        # Raised after the transaction, because the failed attempt must stay counted.
        raise HTTPException(422, {"code": "INVALID_EMAIL_OTP", "attempts_remaining": MAX_ATTEMPTS - failed_attempts})


def new_code():
    return f"{secrets.randbelow(1_000_000):06d}"


def update_code(db, challenge_id, **values):
    db.execute(update(email_payment_codes).where(email_payment_codes.c.challenge_id == challenge_id).values(**values))
