"""Topic 1 trained with one thread. Are repeated one-thread trainings identical without any other setting?"""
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
y = train.isFraud.to_numpy(dtype=int)
model = make_candidate('lightgbm', float((y == 0).sum() / (y == 1).sum()))
model.set_params(n_jobs=1)
score = model.fit(train[names], y).predict_proba(val[names])[:, 1]
print('RESULT one thread', hashlib.sha256(score.tobytes()).hexdigest()[:12], int(((val.isFraud == 1) & (score < .71)).sum()), flush=True)
