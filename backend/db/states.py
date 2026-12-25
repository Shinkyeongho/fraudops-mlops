"""Words stored with a payment. Clients, alerts and the dashboard read the same words."""

# decisions.response_status
PROCEED = "PROCEED"
AUTH_REQUIRED = "AUTH_REQUIRED"
AUTH_RETRY_AVAILABLE = "AUTH_RETRY_AVAILABLE"
BLOCKED = "BLOCKED"
HELD = "HELD"

# pass_challenges.status
PENDING = "PENDING"
VERIFIED = "VERIFIED"
FAILED = "FAILED"
UNAVAILABLE = "UNAVAILABLE"
EXPIRED = "EXPIRED"

# decisions.reason that the score alone decides
LOW_RISK = "LOW_RISK"
RISK_SIGNAL = "RISK_SIGNAL"
HIGH_RISK = "HIGH_RISK"

# How a customer confirms a payment
PASS_MOCK = "PASS_MOCK"
PASSKEY = "PASSKEY"
EMAIL_OTP = "EMAIL_OTP"
REASON_PREFIX = {PASS_MOCK: "PASS", PASSKEY: "PASSKEY", EMAIL_OTP: "EMAIL_OTP"}


def auth_reason(method, event):
    """decisions.reason after an authentication step, such as PASSKEY_EXPIRED."""
    return f"{REASON_PREFIX[method]}_{event}"
