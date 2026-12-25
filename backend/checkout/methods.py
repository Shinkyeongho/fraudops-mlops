"""The authentication methods that FRAUDOPS_AUTH_METHOD can select.

To add one, write a class with the members below, register it here, name it in backend/db/states.py and
add its routes to backend/api.

    name            value of FRAUDOPS_AUTH_METHOD
    email_hint      masked address a code was sent to, or None
    ready_columns   columns that /health/ready reads, grouped by table
    account(header) account that owns the payment, or None when payments have no owner
"""

import os

from backend.checkout.email_otp import EmailOTP
from backend.checkout.mock_pass import MockPass
from backend.checkout.passkeys import Passkeys
from backend.db.states import EMAIL_OTP, PASS_MOCK, PASSKEY

METHODS = {PASS_MOCK: MockPass, EMAIL_OTP: EmailOTP, PASSKEY: Passkeys.from_env}


def method_from_env(store):
    name = os.getenv("FRAUDOPS_AUTH_METHOD", PASS_MOCK)
    if name not in METHODS:
        *others, last = METHODS
        raise ValueError(f"FRAUDOPS_AUTH_METHOD must be {', '.join(others)} or {last}")
    return METHODS[name](store)
