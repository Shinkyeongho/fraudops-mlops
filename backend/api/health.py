from fastapi import APIRouter
from sqlalchemy import select

from backend.checkout.score_policy import require_current_policy
from backend.db.tables import alert_reads, challenges, fraud_labels, passkey_transactions, transaction_review_signals

# Reading one row of each shows that the migrations of database/ were applied.
READY_COLUMNS = (
    (challenges.c.challenge_id,), (alert_reads.c.alert_id,),
    (fraud_labels.c.transaction_id, fraud_labels.c.is_fraud, fraud_labels.c.labeled_at),
    (transaction_review_signals.c.transaction_id,), (passkey_transactions.c.transaction_id,),
)


def health_routes(store, method):
    router = APIRouter()

    @router.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/health/ready")
    def ready():
        with store.engine.connect() as db:
            require_current_policy(db)
            for columns in (*READY_COLUMNS, *method.ready_columns):
                db.execute(select(*columns).limit(1))
        return {"database": "ready"}

    return router
