"""Follow-up to A (added after seeing seed 42): can the recorded Airflow run be reproduced exactly?

Run with the Airflow environment (pandas 2.3.3, LightGBM 4.6.0, XGBoost 3.4.1).
Usage: airflow_versions.py <text|pandas2> <lightgbm|xgboost>
  text     only the customer-key rule of pandas 2.3
  pandas2  the whole feature step under real pandas 2.3.3 (pandas2_gold.py)
"""
import os
import sys
import time
import numpy as np
from paths import OUT
from training.candidates import make_candidate
inputs, kind = sys.argv[1:]
target = f'{OUT}/versions/airflow-{inputs}-{kind}-42.npy'
if not os.path.exists(target):
    data = np.load(f'{OUT}/labels.npz')
    y = data['fraud'].astype(int)
    n = int((data['day'] <= 145).sum())
    X = np.load(f'{OUT}/versions/{inputs}.npy', mmap_mode='r')
    t = time.time()
    model = make_candidate(kind, float((y[:n] == 0).sum() / (y[:n] == 1).sum()), 42)
    model.fit(X[:n], y[:n])
    np.save(target, model.predict_proba(X[n:])[:, 1])
    print(inputs, kind, round(time.time() - t), 's', flush=True)
