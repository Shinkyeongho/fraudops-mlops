"""Does the recommended comparison (same number of reviews, 95% lower bound above -1 point) give the same answer for repeated trainings?

Recall for the 1,132 highest scores of days 162-182 against v1. Days are drawn again 10,000 times, both models on the same days.
"""
import glob
import json
import os
import numpy as np
from paths import OUT

data = np.load(f'{OUT}/labels.npz')
day, y = data['day'], data['fraud'].astype(int)
window = (day >= 162) & (day <= 182)
d, fraud = day[window] - 162, y[window] == 1
v1 = np.load(f'{OUT}/scores/v1-101-42.npy')[(day[day > 101] >= 162) & (day[day > 101] <= 182)].astype(float)
take = 1132
draws = np.random.default_rng(20261223).integers(0, 21, (10000, 21))
weights = np.stack([(draws == k).sum(1) for k in range(21)], 1)
totals = np.bincount(d[fraud], minlength=21)


def caught(s):
    """Frauds among the highest scores, per day. The cut-off is set once on the whole window, as in the report."""
    top = np.argsort(-s, kind='stable')[:take]
    return np.bincount(d[top][fraud[top]], minlength=21)


base = caught(v1)
result = {}
names = sorted(glob.glob(f'{OUT}/versions/again-*.npy') + glob.glob(f'{OUT}/versions/way-*.npy')) + [
    f'{OUT}/versions/{n}.npy' for n in ('lightgbm-text-42', 'airflow-text-lightgbm-42', 'airflow-pandas2-lightgbm-42', 'lightgbm-missing-42',
                                        'xgboost-text-42', 'xgboost-missing-42', 'airflow-pandas2-xgboost-42')]
for path in names:
    s = np.load(path)[(day[day > 145] >= 162) & (day[day > 145] <= 182)].astype(float)
    new = caught(s)
    gap = 100 * (weights @ (new - base)) / (weights @ totals)
    name = os.path.basename(path)[:-4]
    result[name] = {'missed_71': int((fraud & (s < .71)).sum()), 'recall_top': round(100 * new.sum() / totals.sum(), 2),
                    'gap': round(100 * (new - base).sum() / totals.sum(), 2), 'low': round(float(np.percentile(gap, 2.5)), 2)}
    result[name]['passes'] = result[name]['low'] > -1
    print(name, result[name])
json.dump(result, open(f'{OUT}/repeat-same-count.json', 'w'), indent=1)
