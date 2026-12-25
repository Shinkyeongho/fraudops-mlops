from typing import Annotated

from fastapi import APIRouter, Depends

from backend.api.access import require_named_admin
from backend.api.fields import IdempotencyKey
from backend.checkout.score_policy import PolicyChange, change_policy, policy_history


def policy_routes(store, admin_sessions):
    router = APIRouter()
    named_admin = Depends(require_named_admin(admin_sessions))

    @router.get("/admin/policy", dependencies=[named_admin])
    def admin_score_policy():
        return policy_history(store.engine)

    @router.post("/admin/policy")
    def admin_change_policy(
        payload: PolicyChange, idempotency_key: IdempotencyKey, actor: Annotated[dict[str, str], named_admin],
    ):
        return change_policy(store, idempotency_key, actor["username"], payload)

    return router
