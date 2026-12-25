"""Does LightGBM's documented setting for stable results make repeated trainings identical? Same file as repeat_training.py."""
import hashlib
import json
import sys
import pandas as pd
from paths import HERE
sys.path.insert(0, str(HERE / 'repo/ml'))
from training.candidates import make_candidate

first = min((HERE / 'run/repeat-original/service-requests').glob('*/status.json'), key=lambda p: json.loads(p.read_text())['request_id'])
snapshot = first.parent / 'snapshot'
names = json.loads((snapshot / 'feature_list.json').read_text())
train, val = (pd.read_parquet(snapshot / f'{part}.parquet') for part in ('train', 'validation'))
for frame in (train, val):
    frame[names] = frame[names].replace([float('inf'), float('-inf')], float('nan'))
y = train.isFraud.to_numpy(dtype=int)
model = make_candidate('lightgbm', float((y == 0).sum() / (y == 1).sum()))
model.set_params(deterministic=True, force_row_wise=True, n_jobs=int(sys.argv[1]))
score = model.fit(train[names], y).predict_proba(val[names])[:, 1]
fraud = val.isFraud.to_numpy() == 1
print('RESULT deterministic threads', sys.argv[1], hashlib.sha256(score.tobytes()).hexdigest()[:12], int((fraud & (score < .71)).sum()), flush=True)
