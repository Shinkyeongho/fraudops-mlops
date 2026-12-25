"""Score a new payment, decide on it and save it once per idempotency key."""

import hashlib
import logging
from dataclasses import replace
from decimal import ROUND_DOWN, Decimal

from backend.checkout.decision import choose_action
from backend.checkout.score_policy import policy_version, require_current_policy
from backend.db.states import HELD

LOGGER = logging.getLogger(__name__)
STORED_SCORE = Decimal("0.000000001")  # predictions.risk_score keeps nine decimals


def submit_payment(store, scorer, method, *, amount, currency, features, idempotency_key, account_id, request_id):
    """Return the transaction id. The same key and payment always return the first one."""
    scope = idempotency_key if account_id is None else f"{account_id}\0{idempotency_key}"
    key = hashlib.sha256(scope.encode()).hexdigest()
    payload = (amount, currency, features)
    transaction_id = store.find(key, payload)
    if transaction_id is not None:
        return transaction_id

    with store.engine.connect() as db:
        policy = require_current_policy(db)
    version = policy_version(policy)
    score = scorer.score(amount, features, currency=currency)
    if score.value is not None:
        # Decide on the score as it is stored, so that the record explains the decision.
        score = replace(score, value=score.value.quantize(STORED_SCORE, rounding=ROUND_DOWN))
    status, reason = choose_action(score, policy, method.name)
    transaction_id = store.create(key, payload, score, status, reason, version, account_id)
    if status == HELD:
        LOGGER.warning("prediction_held request_id=%s transaction_id=%s reason=%s version=%s policy=%s",
                       request_id, transaction_id, reason, score.version, version)
    return transaction_id
