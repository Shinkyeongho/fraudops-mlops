"""Assemble the backend. Everything the routes use is created or passed in here."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI

from backend.admin.airflow import AirflowClient
from backend.api.access import require_admin, require_key
from backend.api.email_otp import email_routes
from backend.api.errors import install_error_handlers
from backend.api.health import health_routes
from backend.api.models import model_routes
from backend.api.operations import operation_routes
from backend.api.passkeys import passkey_routes
from backend.api.payments import payment_routes
from backend.api.retraining import retraining_routes
from backend.api.score_policy import policy_routes
from backend.api.sessions import prevent_admin_caching, session_routes
from backend.checkout.methods import method_from_env
from backend.db.engine import mysql_engine
from backend.db.payments import Store
from backend.serving.scoring import scorer_from_env


def create_app(*, store=None, scorer=None, admin_sessions=None, airflow=None):
    """Use the given parts, and create the others from environment variables."""
    store = store if store is not None else Store(mysql_engine())
    airflow = airflow if airflow is not None else AirflowClient()
    method = method_from_env(store)
    scorer = scorer if scorer is not None else scorer_from_env()

    @asynccontextmanager
    async def lifespan(_):
        yield
        if hasattr(scorer, "close"):
            scorer.close()
        store.engine.dispose()

    app = FastAPI(title="FraudOps backend", lifespan=lifespan)
    install_error_handlers(app)
    pg = Depends(require_key("FRAUDOPS_PG_KEY"))
    admin = Depends(require_admin(admin_sessions))
    if admin_sessions is not None:
        app.include_router(session_routes(admin_sessions))
        prevent_admin_caching(app)
    for router in (
        health_routes(store, method),
        payment_routes(store, scorer, method, pg),
        email_routes(method, pg),
        passkey_routes(store, method, pg),
        policy_routes(store, admin_sessions),
        retraining_routes(store, airflow, admin),
        model_routes(store, scorer, admin_sessions, admin),
        operation_routes(store, admin),
    ):
        app.include_router(router)
    return app


app = create_app()
