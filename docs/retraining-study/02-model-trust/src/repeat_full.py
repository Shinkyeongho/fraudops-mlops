"""Follow-up to A: how much does a model change when nothing changes? Same file, seed and versions, trained again.

Counts missed frauds (71), blocked normal transactions (81), recall for the same number of reviews (1,132) and the
team's approval, then compares the scores with the run stored earlier.
Usage: repeat_full.py <inputs> <lightgbm|xgboost> <number of this repeat> <stored earlier run>
"""
import json
import sys
import time
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from paths import OUT
from training.candidates import make_candidate
inputs, kind, number, stored = sys.argv[1:]
data = np.load(f'{OUT}/labels.npz')
y, day = data['fraud'].astype(int), data['day']
n = int((day <= 145).sum())
X = np.load(f'{OUT}/versions/{inputs}.npy', mmap_mode='r')
started = time.time()
model = make_candidate(kind, float((y[:n] == 0).sum() / (y[:n] == 1).sum()), 42)
model.fit(X[:n], y[:n])
score = model.predict_proba(X[n:])[:, 1]
np.save(f'{OUT}/versions/again-{pd.__version__}-{inputs}-{kind}-{number}.npy', score)
fraud = y[(day >= 162) & (day <= 182)] == 1


def look(s):
    s = s.astype(float)
    block, auth = s >= .81, s >= .71
    top = np.argsort(-s, kind='stable')[:1132]
    return {'ap': average_precision_score(fraud, s), 'missed': int((fraud & ~auth).sum()), 'blocked_normal': int((block & ~fraud).sum()),
            'recall_top': fraud[top].mean() * 1132 / fraud.sum(), 'r81': (block & fraud).sum() / fraud.sum(),
            'r71': (auth & fraud).sum() / fraud.sum(), 'p81': (block & fraud).sum() / block.sum(), 'rate': block.mean()}


def approved(new, old):
    return bool(new['ap'] - old['ap'] >= .005 and new['r81'] >= old['r81'] and new['r71'] >= old['r71']
                and old['p81'] - new['p81'] <= .02 and abs(new['rate'] / old['rate'] - 1) <= .3)


v1 = look(np.load(f'{OUT}/scores/v1-101-42.npy')[(day[day > 101] >= 162) & (day[day > 101] <= 182)])
window = (day[n:] >= 162) & (day[n:] <= 182)
before = np.load(f'{OUT}/versions/{stored}.npy')
result = {}
for name, s in (('stored', before), ('again', score)):
    r = look(s[window])
    result[name] = {'missed': r['missed'], 'blocked_normal': r['blocked_normal'], 'recall_top': round(float(r['recall_top']), 4), 'approved': approved(r, v1)}
print('RESULT', json.dumps({'pandas': pd.__version__, 'inputs': inputs, 'kind': kind, 'number': number, **result, 'v1_missed': v1['missed'],
                            'identical': bool((before == score).all()), 'largest_gap': round(float(abs(before - score).max()), 4),
                            'seconds': round(time.time() - started)}), flush=True)
