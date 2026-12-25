from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from backend.api.access import customer_account
from backend.api.fields import Key
from backend.api.responses import serialize
from backend.db.states import PASSKEY


class PasskeyRegistration(BaseModel):
    request_id: Key
    credential: dict[str, Any]


class PasskeyResponse(BaseModel):
    challenge_id: Key
    credential: dict[str, Any]


def passkey_routes(store, method, pg):
    router = APIRouter()
    Account = Annotated[str, Depends(customer_account(method, PASSKEY, "Passkey"))]

    @router.post("/passkeys/register/options")
    def passkey_registration_options(account_id: Account):
        return method.registration_options(account_id)

    @router.post("/passkeys/register/verify")
    def register_passkey(registration: PasskeyRegistration, account_id: Account):
        return method.register(account_id, registration.request_id, registration.credential)

    @router.post("/transactions/{transaction_id}/passkey/options", dependencies=[pg])
    def payment_passkey_options(transaction_id: int, account_id: Account):
        return method.payment_options(transaction_id, account_id)

    @router.post("/transactions/{transaction_id}/passkey/verify", dependencies=[pg])
    def verify_payment_passkey(transaction_id: int, response: PasskeyResponse, account_id: Account):
        return serialize(transaction_id, method.verify_payment(
            transaction_id, account_id, response.challenge_id, response.credential,
        ))

    @router.post("/transactions/{transaction_id}/passkey/retry", dependencies=[pg])
    def retry_payment_passkey(transaction_id: int, account_id: Account):
        return serialize(transaction_id, store.retry(transaction_id, account_id))

    return router
