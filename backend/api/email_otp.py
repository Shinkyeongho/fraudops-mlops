from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StrictStr

from backend.api.access import customer_account
from backend.api.fields import Key
from backend.api.responses import serialize
from backend.db.states import EMAIL_OTP


class EmailOTPResponse(BaseModel):
    challenge_id: Key
    code: Annotated[StrictStr, Field(pattern=r"^[0-9]{6}$")]


def email_routes(method, pg):
    router = APIRouter(prefix="/transactions/{transaction_id}/email", dependencies=[pg])
    Account = Annotated[str, Depends(customer_account(method, EMAIL_OTP, "Email"))]

    def respond(transaction_id, snapshot):
        return serialize(transaction_id, snapshot, email_hint=method.email_hint)

    @router.post("/send")
    def send_email_code(transaction_id: int, account_id: Account):
        return respond(transaction_id, method.send(transaction_id, account_id))

    @router.post("/verify")
    def verify_email_code(transaction_id: int, response: EmailOTPResponse, account_id: Account):
        return respond(transaction_id, method.verify(transaction_id, account_id, response.challenge_id, response.code))

    @router.post("/retry")
    def resend_email_code(transaction_id: int, account_id: Account):
        return respond(transaction_id, method.send(transaction_id, account_id, retry=True))

    return router
