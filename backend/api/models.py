import os

from fastapi import APIRouter, HTTPException, Request

from backend.api.fields import IdempotencyKey
from backend.serving import transitions
from backend.serving.registry import model_info


def model_routes(store, scorer, admin_sessions, admin):
    router = APIRouter(prefix="/admin/models")
    transitions_enabled = os.getenv("FRAUDOPS_MODEL_ROLLOUT_ENABLED") == "1" and admin_sessions is not None

    @router.get("/current", dependencies=[admin])
    def admin_current_model():
        if hasattr(scorer, "model_info"):
            return scorer.model_info()
        return model_info(versions={}, serving=None)

    @router.get("/transitions", dependencies=[admin])
    def admin_model_transitions():
        if not transitions_enabled:
            return {"enabled": False, "items": []}
        with store.engine.connect() as db:
            return {"enabled": True, "items": transitions.history(db)}

    @router.post("/transitions", status_code=202)
    def admin_request_model_transition(request: Request, payload: transitions.TransitionRequest,
                                       idempotency_key: IdempotencyKey):
        if not transitions_enabled:
            raise HTTPException(503, "Model transitions are disabled")
        actor = admin_sessions.require_session(request)["username"]
        return transitions.submit(store.engine, idempotency_key, actor, payload)

    return router
