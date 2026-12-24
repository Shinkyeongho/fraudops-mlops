"""Run the two-candidate comparison on one synthetic team Gold snapshot (before/after check).

PYTHONPATH must point at the airflow/dags directory under test; FRAUDOPS_ML_SOURCE at ml/.
The snapshot is synthetic (not IEEE-CIS); it only shows that the code change keeps the numbers.
"""
import argparse
import json
import os
from pathlib import Path

import numpy as np
import pandas as pd

from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.data.gold_snapshot import write_team_gold
from fraudops_pipeline.rules.team_ml import use_ml_source

use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
import config  # noqa: E402
from preprocessing.silver import build  # noqa: E402


def make_snapshot(path):
    rng = np.random.default_rng(1221)
    n = 16000
    day = np.sort(rng.integers(0, 40, n))
    amount = np.round(rng.lognormal(4, 1, n), 2)
    card1 = rng.integers(1000, 1060, n)
    d1 = rng.integers(0, 300, n).astype(float)
    logit = -3.2 + 0.9 * (amount > 150) + 0.04 * (card1 % 7) + 1.2 * (d1 < 20) + rng.normal(0, .8, n)
    fraud = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    tx = pd.DataFrame({'TransactionID': np.arange(1, n + 1), 'TransactionDT': day * 86400 + 3600,
                       'TransactionAmt': amount, 'ProductCD': rng.choice(['W', 'C', 'R'], n),
                       'card1': card1, 'card2': rng.integers(100, 120, n), 'addr1': rng.integers(200, 230, n),
                       'D1': d1, 'isFraud': fraud})
    silver = build(tx, pd.DataFrame({'TransactionID': [1], 'DeviceType': ['desktop']}))
    write_team_gold(silver, path, days=[0, 27, 33, 39], as_of_day=159, previous_cutoff=119,
                    maturity_days=120, source_hash='synthetic-policy-equivalence', file_format='parquet')
    validation = pd.read_parquet(path / 'validation.parquet')
    y = validation.isFraud.to_numpy()
    reference = np.clip(0.35 * y + rng.beta(2, 2.5, len(y)) * 0.65, 0, 1)
    pd.DataFrame({'TransactionID': validation.TransactionID.astype(str), 'risk_score': reference}).to_csv(
        path / 'reference_scores.csv', index=False)
    (path / 'reference.json').write_text(json.dumps({
        'kind': 'verified_v1_export', 'algorithm': 'lightgbm', 'model_version': '1', 'as_of_day': 159,
        'validation_sha256': sha256(path / 'validation.parquet')}, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not args.snapshot.exists():
        make_snapshot(args.snapshot)
    # Synthetic size only: the operating minimums (10,000 / 300 / 200) are not changed in the code.
    config.RETRAIN_MIN_NEW_LABELS, config.RETRAIN_MIN_NEW_FRAUD = 1000, 50
    os.environ['FRAUDOPS_MIN_EVALUATION_FRAUD'] = '50'
    result = run_candidate(args.snapshot, args.output, 159, candidate_model='both')
    print(json.dumps({'status': result['status'], 'counts': result['counts'],
                      'selected': result['comparison'].get('selected')}, indent=2))


if __name__ == '__main__':
    main()
