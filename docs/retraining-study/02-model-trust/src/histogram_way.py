"""Follow-up to A: does LightGBM's histogram method explain why the recorded Airflow run was not reproduced exactly?

The method is chosen by a short timing test at the start of each training unless it is forced. Same inputs, seed and
versions as airflow_versions.py (pandas 2.3.3, LightGBM 4.6.0). The recorded run missed 1,278 frauds and blocked 96
normal transactions.
Usage: histogram_way.py <text|pandas2> <auto|col|row>
"""
import sys
import time
import numpy as np
from paths import OUT
from training.candidates import make_candidate
inputs, way = sys.argv[1:]
data = np.load(f'{OUT}/labels.npz')
y, day = data['fraud'].astype(int), data['day']
n = int((day <= 145).sum())
X = np.load(f'{OUT}/versions/{inputs}.npy', mmap_mode='r')
started = time.time()
model = make_candidate('lightgbm', float((y[:n] == 0).sum() / (y[:n] == 1).sum()), 42)
model.set_params(verbosity=1, **({} if way == 'auto' else {f'force_{way}_wise': True}))
model.fit(X[:n], y[:n])
score = model.predict_proba(X[n:])[:, 1]
np.save(f'{OUT}/versions/way-{inputs}-{way}-42.npy', score)
window = (day[n:] >= 162) & (day[n:] <= 182)
s, fraud = score[window], y[n:][window] == 1
before = np.load(f'{OUT}/versions/airflow-{inputs}-lightgbm-42.npy')
print('RESULT', inputs, way, 'missed', int((fraud & (s < .71)).sum()), 'blocked normal', int((~fraud & (s >= .81)).sum()),
      'same as before', bool((before == score).all()), 'largest gap', float(abs(before - score).max()), round(time.time() - started), 's', flush=True)
