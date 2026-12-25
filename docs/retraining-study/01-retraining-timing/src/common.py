"""Shared settings for the retraining-timing experiment. Reads the project code at commit cb70ab8, never writes to it.

Data, project code and results default to the git-ignored work folder of this study; see its README.
"""
import os
import sys
from pathlib import Path

WORK = Path(__file__).resolve().parents[2] / 'work'
TEAM = Path(os.environ.get('FRAUDOPS_REPO', WORK / 'repo'))
RAW = Path(os.environ.get('IEEE_RAW', WORK / 'raw'))
OUT = Path(os.environ.get('EXP_OUT', WORK / 'out'))
sys.path[:0] = [str(TEAM / 'ml'), str(TEAM / 'airflow' / 'dags')]

START = 91                      # first simulated operating day
WEEKS = 13                      # 91-97, ..., 175-181 (day 182 is an incomplete week and is not used)
DELAYS = (28, 14, 56)           # days until a label is confirmed (4, 2, 8 weeks); 28 is the main setting
SEEDS = (42, 11, 101)           # same seeds as the team tuning experiment
ALERT_RATE = 1132 / 58731       # share of transactions v1 sent to auth or block (>= 71 points) on days 162-182


def week_start(k):
    return START + 7 * k


def cutoff(k, delay):
    """Last transaction day whose label is confirmed when week k starts."""
    return week_start(k) - 1 - delay


def load_silver():
    import pandas as pd
    path = OUT / 'silver.parquet'
    if path.exists():
        return pd.read_parquet(path)
    from preprocessing.silver import build
    silver = build(pd.read_csv(RAW / 'train_transaction.csv', low_memory=False),
                   pd.read_csv(RAW / 'train_identity.csv', low_memory=False))
    path.parent.mkdir(parents=True, exist_ok=True)
    silver.to_parquet(path, index=False)
    return silver
