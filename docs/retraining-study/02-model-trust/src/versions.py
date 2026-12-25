"""Experiment A: same data, settings and seeds; only the rule for customer keys with a missing part changes.

'missing' = pandas 3.1 (key stays empty), 'text' = pandas 2.3 (missing part becomes the text nan).
Usage: versions.py gold | versions.py train
"""
import sys
import time
from paths import *
import numpy as np

HERE = OUT / 'versions'
SPLITS = {'train': (1, 145), 'selection': (146, 161), 'final': (162, 182)}


def gold():
    from preprocessing import features
    from uid_versions import key_pandas2
    s = load_silver()
    HERE.mkdir(exist_ok=True)
    original = features.add_uid
    for rule, key in (('missing', original), ('text', key_pandas2)):
        features.add_uid = key
        fb = features.FeatureBuilder().fit(s[s.day <= 145])
        X = np.concatenate([fb.transform(s.iloc[a:a + 60000]).to_numpy(dtype=np.float32) for a in range(0, len(s), 60000)])
        np.save(HERE / f'{rule}.npy', X)
        print(rule, X.shape, flush=True)
        del X, fb


def train():
    import joblib
    from training.candidates import make_candidate
    data = np.load(OUT / 'labels.npz')
    day, y = data['day'], data['fraud'].astype(int)
    n = int((day <= 145).sum())
    weight = float((y[:n] == 0).sum() / (y[:n] == 1).sum())
    for seed in SEEDS:
        for kind in ('xgboost', 'lightgbm'):
            for rule in ('text', 'missing'):
                other = 'missing' if rule == 'text' else 'text'
                target = HERE / f'{kind}-{rule}-served-{other}-{seed}.npy'  # written last
                if target.exists():
                    continue
                X = np.load(HERE / f'{rule}.npy', mmap_mode='r')
                t = time.time()
                model = make_candidate(kind, weight, seed)
                model.fit(X[:n], y[:n])
                joblib.dump(model, HERE / f'{kind}-{rule}-{seed}.joblib')
                np.save(HERE / f'{kind}-{rule}-{seed}.npy', model.predict_proba(X[n:])[:, 1])
                # Same model, but the serving side builds customer keys with the other rule (training-serving skew).
                np.save(target, model.predict_proba(np.load(HERE / f'{other}.npy', mmap_mode='r')[n:])[:, 1])
                print(kind, rule, seed, round(time.time() - t), 's', flush=True)


if __name__ == '__main__':
    {'gold': gold, 'train': train}[sys.argv[1]]()
