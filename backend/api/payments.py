"""Payments, and the mock PASS result that a test sends for them."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr, field_validator

from backend.api.access import customer_account, require_key
from backend.api.responses import serialize
from backend.checkout.submit import submit_payment
from backend.db.states import PASS_MOCK

FeatureValue = StrictInt | StrictFloat | StrictStr | None
# Answers and the amount must not arrive as model inputs.
EXCLUDED_FEATURES = {"isfraud", "fraud_label", "label_status", "transactionid", "transactionamt"}


class Payment(BaseModel):
    amount: Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=6, allow_inf_nan=False)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    features: dict[str, FeatureValue] = Field(default_factory=dict)

    @field_validator("features")
    @classmethod
    def validate_features(cls, features):
        if any(key.casefold() in EXCLUDED_FEATURES for key in features):
            raise ValueError("Send scoring features only; amount belongs in the amount field")
        if any(isinstance(value, float) and not (-float("inf") < value < float("inf")) for value in features.values()):
            raise ValueError("Use null for unavailable features")
        return features


class PassResult(BaseModel):
    result: Literal["verified", "failed", "unavailable"]


def payment_routes(store, scorer, method, pg):
    router = APIRouter()
    Account = Annotated[str | None, Depends(customer_account(method))]

    def respond(transaction_id, snapshot, **options):
        return serialize(transaction_id, snapshot, email_hint=method.email_hint, **options)

    def require_mock_pass():
        if method.name != PASS_MOCK:
            raise HTTPException(404, "Mock PASS authentication is disabled")

    @router.post("/transactions", dependencies=[pg])
    def submit(
        request: Request, payment: Payment,
        idempotency_key: Annotated[str, Header(min_length=1, max_length=128)], account_id: Account,
    ):
        request.state.request_id = uuid4().hex
        transaction_id = submit_payment(
            store, scorer, method, amount=payment.amount, currency=payment.currency, features=payment.features,
            idempotency_key=idempotency_key, account_id=account_id, request_id=request.state.request_id,
        )
        return respond(transaction_id, store.get(transaction_id, account_id))

    @router.get("/transactions/{transaction_id}", dependencies=[pg])
    def status(transaction_id: int, account_id: Account):
        return respond(transaction_id, store.get(transaction_id, account_id))

    @router.post("/transactions/{transaction_id}/pass/retry", dependencies=[pg])
    def retry(transaction_id: int):
        require_mock_pass()
        return respond(transaction_id, store.retry(transaction_id))

    @router.post("/demo/pass/{transaction_id}/{challenge_id}",
                 dependencies=[Depends(require_key("FRAUDOPS_PASS_DEMO_KEY"))])
    def pass_result(transaction_id: int, challenge_id: str, outcome: PassResult):
        require_mock_pass()
        snapshot = method.complete(transaction_id, challenge_id, outcome.result.upper())
        return respond(transaction_id, snapshot, show_challenge=False)

    return router
