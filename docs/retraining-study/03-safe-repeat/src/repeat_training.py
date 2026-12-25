"""Why do repeated runs of the unchanged DAG give slightly different models from the same training file?

LightGBM times two ways of building histograms at the start of every training and keeps the faster one, unless one is
forced. The sums are added in a different order, so the trees can differ. This trains on the training file of the first
run several times and says which way was used. Run with the Airflow environment.
Usage: repeat_training.py <auto|col|row> <times>
"""
import json
import subprocess
import sys
import time
from paths import HERE

ONE = '''
import hashlib, json, sys
import pandas as pd
sys.path.insert(0, %r)
from training.candidates import make_candidate
snapshot, way = sys.argv[1:]
names = json.load(open(snapshot + '/feature_list.json'))
train, val = (pd.read_parquet(f'{snapshot}/{part}.parquet') for part in ('train', 'validation'))
for frame in (train, val):
    frame[names] = frame[names].replace([float('inf'), float('-inf')], float('nan'))
y = train.isFraud.to_numpy(dtype=int)
model = make_candidate('lightgbm', float((y == 0).sum() / (y == 1).sum()))
model.set_params(verbosity=1, **({} if way == 'auto' else {f'force_{way}_wise': True}))
model.fit(train[names], y)
score = model.predict_proba(val[names])[:, 1]
fraud = val.isFraud.to_numpy() == 1
print('RESULT', json.dumps({'scores': hashlib.sha256(score.tobytes()).hexdigest()[:12], 'missed_71': int((fraud & (score < .71)).sum())}))
''' % str(HERE / 'repo/ml')

way, times = sys.argv[1], int(sys.argv[2])
first = min((HERE / 'run/repeat-original/service-requests').glob('*/status.json'), key=lambda p: json.loads(p.read_text())['request_id'])
for i in range(times):
    t = time.time()
    done = subprocess.run([sys.executable, '-c', ONE, str(first.parent / 'snapshot'), way], capture_output=True, text=True)
    text = done.stdout + done.stderr
    chosen = [line.split('Auto-choosing ')[1].split(' multi')[0] for line in text.splitlines() if 'Auto-choosing' in line]
    result = [line for line in text.splitlines() if line.startswith('RESULT')]
    print(way, i, chosen or 'forced', result or text[-1500:], round(time.time() - t, 1), 's', flush=True)
