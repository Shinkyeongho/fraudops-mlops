"""Mock PASS: a test endpoint reports the result that a carrier app would send."""

from backend.db.payments import TransactionMissing
from backend.db.states import AUTH_REQUIRED, BLOCKED, FAILED, HELD, PASS_MOCK, PENDING, PROCEED, UNAVAILABLE, VERIFIED

STATUS_AFTER = {VERIFIED: PROCEED, FAILED: BLOCKED, UNAVAILABLE: HELD}


class MockPass:
    name = PASS_MOCK
    email_hint = None
    ready_columns = ()

    def __init__(self, store):
        self.store = store

    def account(self, authorization):
        """Mock PASS payments have no owner."""
        return None

    def complete(self, transaction_id, challenge_id, result):
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id)
            if not snapshot.attempts or snapshot.attempts[-1].challenge_id != challenge_id:
                raise TransactionMissing()
            if snapshot.attempts[-1].status == PENDING and snapshot.decision.response_status == AUTH_REQUIRED:
                return self.store.resolve_payment_auth(db, transaction_id, snapshot, result, STATUS_AFTER[result])
            return snapshot
