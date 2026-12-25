"""Reconcile model transitions outside the Deployment being rolled out."""

import logging
from time import sleep

from sqlalchemy import text

from backend.db.engine import mysql_engine
from backend.serving.deployment import Deployment
from backend.serving.rollout import advance
from backend.serving.transitions import next_transition

LOG = logging.getLogger(__name__)
LOCK = text("SELECT GET_LOCK('fraudops.model-rollout', 0)")
RELEASE = text("SELECT RELEASE_LOCK('fraudops.model-rollout')")


def run_once(engine, deployment, registry):
    """Advance one request, unless another worker holds the lock."""
    with engine.connect() as db:
        if db.scalar(LOCK) != 1:
            return
        try:
            pending = next_transition(db)
            if pending is not None:
                advance(db, pending, deployment, registry)
        finally:
            db.scalar(RELEASE)


def main():
    from mlflow import MlflowClient

    logging.basicConfig(level=logging.INFO)
    engine, deployment, registry = mysql_engine(), Deployment(), MlflowClient()
    while True:
        try:
            run_once(engine, deployment, registry)
        except Exception as error:
            LOG.warning("Model rollout worker will retry (%s)", type(error).__name__)
        sleep(5)


if __name__ == "__main__":
    main()
