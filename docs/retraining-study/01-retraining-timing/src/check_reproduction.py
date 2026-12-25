"""Compare the two reproduction models with the numbers the team published (tolerance written before running)."""
from common import *
import numpy as np
from sklearn.metrics import average_precision_score

data = np.load(OUT / 'labels.npz')
day, fraud = data['day'], data['fraud'] == 1
EXPECTED = [('v1', 101, 102, 130, 'ap', .6663), ('v1', 101, 162, 182, 'ap', .5287),
            ('candidate', 145, 162, 182, 'ap', .6069), ('candidate', 145, 162, 182, 'missed', 1209)]
for kind, end, a, b, metric, expected in EXPECTED:
    path = OUT / 'scores' / f'{kind}-{end}-42.npy'
    if not path.exists():
        print(kind, end, 'not finished')
        continue
    p = np.load(path)
    part = (day[day > end] >= a) & (day[day > end] <= b)
    p, y = p[part], fraud[day > end][part]
    value = average_precision_score(y, p) if metric == 'ap' else int((y & (p < .71)).sum())
    print(kind, (a, b), metric, round(value, 4), 'team', expected, 'difference', round(value - expected, 4),
          'blocked normal', int((~y & (p >= .81)).sum()), 'missed<71', int((y & (p < .71)).sum()))
