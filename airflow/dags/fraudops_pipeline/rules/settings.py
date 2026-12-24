"""Operating minimums and the places that this project reads from the environment."""

import os
from pathlib import Path

from fraudops_pipeline.core.database import connect_mysql

# Training starts only with this many newly confirmed labels and confirmed frauds in the training period.
# With the team ml/ folder configured, its config.py replaces both values (see team_ml.py).
MIN_NEW_LABELS = 10_000
MIN_TRAIN_FRAUD = 300
# A handful of evaluation frauds cannot show that recall is maintained. 200 frauds keep the standard
# error of a recall near 40% at about 3.5 percentage points.
MIN_EVALUATION_FRAUD = 200


def database_connection(read_timeout: int | None = 30):
    """The service database. Reading transactions takes longer than reading one policy row."""
    return connect_mysql('FRAUDOPS_DB', default_database='fraudops', read_timeout=read_timeout)


def database_configured() -> bool:
    return bool(os.getenv('FRAUDOPS_DB_HOST'))


def output_root() -> Path:
    return Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT'])


def model_artifacts() -> Path:
    return Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS'])


def min_evaluation_fraud() -> int:
    return int(os.getenv('FRAUDOPS_MIN_EVALUATION_FRAUD', MIN_EVALUATION_FRAUD))
