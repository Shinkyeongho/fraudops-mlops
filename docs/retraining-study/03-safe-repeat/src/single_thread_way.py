"""Same check as single_thread.py with the histogram method forced. Usage: single_thread_way.py [col|row]"""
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
model.set_params(n_jobs=1, **({} if len(sys.argv) < 2 else {f'force_{sys.argv[1]}_wise': True}))
score = model.fit(train[names], y).predict_proba(val[names])[:, 1]
print('RESULT one thread', sys.argv[1:], hashlib.sha256(score.tobytes()).hexdigest()[:12], int(((val.isFraud == 1) & (score < .71)).sum()), flush=True)
