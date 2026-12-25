"""Tables of the service schema (database/*.sql)."""

from sqlalchemy import (
    JSON, BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, Numeric, String,
    Table, UniqueConstraint, event, insert,
)
from sqlalchemy.dialects.mysql import BIGINT

from backend.db.clock import utc_now

schema = MetaData()
score_policies = Table(
    "score_policies", schema,
    Column("id", Integer, primary_key=True),
    Column("signal", Integer, nullable=False, quote=True),
    Column("auth", Integer, nullable=False),
    Column("block", Integer, nullable=False),
    Column("changed_by", String(64), nullable=False),
    Column("reason", String(500), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("request_key", String(32), unique=True),
    Column("previous_id", ForeignKey("score_policies.id"), unique=True),
)
score_policies.append_constraint(CheckConstraint(
    (score_policies.c.signal >= 1) & (score_policies.c.signal < score_policies.c.auth)
    & (score_policies.c.auth < score_policies.c.block) & (score_policies.c.block <= 100),
    name="ck_score_policies_thresholds",
))


@event.listens_for(score_policies, "after_create")
def seed_score_policy(table, db, **_):
    db.execute(insert(table).values(id=1, signal=51, auth=71, block=81, changed_by="system",
                                    reason="Initial checkout policy", created_at=utc_now()))


transactions = Table(
    "transactions", schema,
    Column("transaction_id", Integer, primary_key=True),
    Column("idempotency_key", String(128), unique=True),
    Column("amount", Numeric(20, 6)),
    Column("currency", String(3)),
    Column("model_features", JSON),
)
predictions = Table(
    "predictions", schema,
    Column("prediction_id", Integer, primary_key=True),
    Column("transaction_id", ForeignKey("transactions.transaction_id")),
    Column("risk_score", Numeric(10, 9)),
    Column("model_version", String(128)),
    Column("prediction_status", String(32)),
)
decisions = Table(
    "decisions", schema,
    Column("decision_id", Integer, primary_key=True),
    Column("prediction_id", ForeignKey("predictions.prediction_id")),
    Column("response_status", String(32)),
    Column("policy_version", String(128)),
    Column("reason", String),
    Column("decided_at", DateTime, nullable=False),
)
challenges = Table(
    "pass_challenges", schema,
    Column("challenge_id", String(32), primary_key=True),
    Column("prediction_id", ForeignKey("predictions.prediction_id")),
    Column("attempt", Integer),
    Column("status", String(16)),
    Column("expires_at", DateTime),
    Column("resolved_at", DateTime),
    UniqueConstraint("prediction_id", "attempt"),
)
email_payment_codes = Table(
    "email_payment_codes", schema,
    Column("challenge_id", String(32), ForeignKey("pass_challenges.challenge_id"), primary_key=True),
    Column("code_digest", LargeBinary(32)),
    Column("failed_attempts", Integer, nullable=False),
)
alert_reads = Table(
    "admin_alert_reads", schema,
    Column("alert_id", ForeignKey("decisions.decision_id"), primary_key=True),
    Column("read_at", DateTime, nullable=False),
)
fraud_labels = Table(
    "fraud_labels", schema,
    Column("transaction_id", ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("is_fraud", Integer, nullable=False),
    Column("labeled_at", DateTime, nullable=False),
)
transaction_review_signals = Table(
    "transaction_review_signals", schema,
    Column("transaction_id", Integer().with_variant(BIGINT(unsigned=True), "mysql"),
           ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("model_version", String(128), nullable=False),
    Column("reasons", JSON, nullable=False),
    Column("detected_at", DateTime, nullable=False),
)
passkey_credentials = Table(
    "passkey_credentials", schema,
    Column("credential_hash", String(64), primary_key=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("credential_id", LargeBinary, nullable=False),
    Column("public_key", LargeBinary, nullable=False),
    Column("sign_count", BigInteger, nullable=False),
)
passkey_registrations = Table(
    "passkey_registrations", schema,
    Column("request_id", String(32), primary_key=True),
    Column("account_id", String(64), nullable=False),
    Column("challenge", LargeBinary(32), nullable=False),
    Column("expires_at", DateTime, nullable=False, index=True),
)
passkey_transactions = Table(
    "passkey_transactions", schema,
    Column("transaction_id", ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("account_id", String(64), nullable=False),
    Column("challenge", LargeBinary(32)),
)
model_transitions = Table(
    "model_transitions", schema,
    Column("id", String(32), primary_key=True),
    Column("action", String(16), nullable=False),
    Column("state", String(24), nullable=False),
    Column("requested_by", String(64), nullable=False),
    Column("reason", String(500), nullable=False),
    Column("expected_version", String(20), nullable=False),
    Column("requested_version", String(20)),
    Column("previous_version", String(20)),
    Column("target_version", String(20)),
    Column("error", String(64)),
    Column("requested_at", DateTime, nullable=False),
    Column("finished_at", DateTime),
)
