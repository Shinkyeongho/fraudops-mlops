"""Turn a risk score into what happens to the payment."""

from backend.db.states import AUTH_REQUIRED, BLOCKED, HELD, HIGH_RISK, LOW_RISK, PROCEED, RISK_SIGNAL, auth_reason


def choose_action(score, policy, auth_method):
    """Return (response_status, reason). Without a score the payment is held for the reason the scorer gives."""
    if score.value is None:
        return HELD, score.reason
    points = score.value * 100
    if points >= policy.block:
        return BLOCKED, HIGH_RISK
    if points >= policy.auth:
        return AUTH_REQUIRED, auth_reason(auth_method, "REQUIRED")
    if points >= policy.signal:
        return PROCEED, RISK_SIGNAL
    return PROCEED, LOW_RISK
