"""How far apart are LightGBM models trained on the same file with the same seed?

Largest score difference between every pair of runs, so that runs giving the same model can be grouped. Also the team approval of each run.
Usage: compare_repeats.py <text|pandas2|missing>
"""
import glob
import itertools
import os
import sys
import numpy as np
from sklearn.metrics import average_precision_score
from paths import OUT

RUNS = OUT / 'versions'
inputs = sys.argv[1]
names = [f'lightgbm-{inputs}-42', f'airflow-{inputs}-lightgbm-42'] + sorted(
    os.path.basename(p)[:-4] for p in glob.glob(f'{RUNS}/way-{inputs}-*.npy') + glob.glob(f'{RUNS}/again-*-{inputs}-lightgbm-*.npy'))
runs = {n: np.load(f'{RUNS}/{n}.npy') for n in names if os.path.exists(f'{RUNS}/{n}.npy')}
data = np.load(OUT / 'labels.npz')
day, y = data['day'], data['fraud'].astype(int)
window = (day[day > 145] >= 162) & (day[day > 145] <= 182)
fraud = y[day > 145][window] == 1


def look(s):
    block, auth = s >= .81, s >= .71
    return (average_precision_score(fraud, s), (block & fraud).sum() / fraud.sum(), (auth & fraud).sum() / fraud.sum(),
            (block & fraud).sum() / block.sum(), block.mean())


v1 = look(np.load(OUT / 'scores/v1-101-42.npy')[(day[day > 101] >= 162) & (day[day > 101] <= 182)].astype(float))
for n, s in runs.items():
    s = s[window].astype(float)
    new = look(s)
    checks = [new[0] - v1[0] >= .005, new[1] >= v1[1], new[2] >= v1[2], v1[3] - new[3] <= .02, abs(new[4] / v1[4] - 1) <= .3]
    print(n, 'missed', int((fraud & (s < .71)).sum()), 'blocked normal', int((~fraud & (s >= .81)).sum()),
          'approved' if all(checks) else 'refused', [bool(c) for c in checks])
for a, b in itertools.combinations(runs, 2):
    print(f'{a} | {b} | largest {abs(runs[a] - runs[b]).max():.6f} | mean {abs(runs[a] - runs[b]).mean():.6f}')
