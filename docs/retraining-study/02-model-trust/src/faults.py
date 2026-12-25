"""Experiment D: train deliberately broken candidates, then ask each approval rule whether it stops them.

Usage: faults.py inputs | faults.py train | faults.py judge
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from paths import *
import numpy as np

CUTOFFS, GAP = (90, 111, 132), 28
FAULTS = ('unconfirmed_labels', 'partial_load', 'identity_missing')
HERE = OUT / 'faults'


def names(c):
    return json.loads((OUT / f'features-{c}.json').read_text())['features']


def identity_columns(features):
    return [j for j, f in enumerate(features) if f.startswith(('id_', 'Device')) or f == 'has_identity']


def training_data(fault, c):
    """Inputs and labels as the broken batch would have delivered them. Returns row numbers, X, y."""
    data = np.load(OUT / 'labels.npz')
    day, y = data['day'].astype(int), data['fraud'].astype(int)
    n = int((day <= c).sum())
    X = np.load(OUT / 'gold' / f'{c}.npy', mmap_mode='r')
    rows, y = np.arange(n), y[:n].copy()
    if fault == 'unconfirmed_labels':
        y[day[:n] > c - 28] = 0
        return X[:n], y
    if fault == 'partial_load':  # customer statistics are also built from the 14 loaded days only
        first = int(np.searchsorted(day[:n], c - 13))
        return np.load(HERE / f'partial-{c}.npy', mmap_mode='r')[:n - first], y[first:]
    if fault == 'identity_missing':
        X = np.array(X[:n])
        features = names(c)
        cols = identity_columns(features)
        empty = X[np.flatnonzero(X[:, features.index('has_identity')] == 0)[0]]  # a row the team code built without identity
        X[:, cols] = empty[cols]
        return X, y
    return X[:n], y


def inputs():
    """The partial load also changes the preprocessing statistics, so its matrix is built from scratch."""
    from preprocessing.features import FeatureBuilder
    HERE.mkdir(exist_ok=True)
    s = load_silver()
    for c in CUTOFFS:
        part = s[s.day > c - 14]
        fb = FeatureBuilder().fit(part[part.day <= c])
        if fb.feature_names != names(c):
            raise ValueError('Column order changed')
        X = np.concatenate([fb.transform(part.iloc[a:a + 60000]).to_numpy(dtype=np.float32) for a in range(0, len(part), 60000)])
        np.save(HERE / f'partial-{c}.npy', X)
        print(c, X.shape, flush=True)


def fit(job):
    fault, c, seed = job
    target = HERE / f'{fault}-{c}-{seed}.npy'
    if target.exists():
        return job, 0
    from training.candidates import make_candidate
    X, y = training_data(fault, c)
    t = time.time()
    model = make_candidate('lightgbm', float((y == 0).sum() / (y == 1).sum()), seed)
    model.set_params(n_jobs=1)
    model.fit(X, y)
    if fault == 'partial_load':
        later = np.load(HERE / f'partial-{c}.npy', mmap_mode='r')[len(y):]
    else:
        day = np.load(OUT / 'labels.npz')['day']
        later = np.load(OUT / 'gold' / f'{c}.npy', mmap_mode='r')[int((day <= c).sum()):]
    np.save(target, model.predict_proba(later)[:, 1])
    return job, time.time() - t


def train():
    HERE.mkdir(exist_ok=True)
    jobs = [(f, c, s) for s in SEEDS for f in FAULTS for c in CUTOFFS]
    with ProcessPoolExecutor(4) as pool:
        for job, seconds in pool.map(fit, jobs):
            print(*job, round(seconds), 's', flush=True)


def profile(fault, c):
    """What a check that never looks at model scores can see in the training batch."""
    X, y = training_data(fault, c)
    features = names(c)
    categorical = [j for j, f in enumerate(features) if f'{f}_freq' in features or f in ('M1', 'M2', 'M3', 'M4', 'M5', 'M6', 'M7', 'M8', 'M9')]
    filled = np.array([1 - np.isnan(X[:, j]).mean() for j in range(X.shape[1])])
    for j in categorical:
        filled[j] = np.mean(np.nan_to_num(X[:, j], nan=-1) != -1)
    day = np.load(OUT / 'labels.npz')['day'].astype(int)
    d = day[:int((day <= c).sum())][-len(y):]
    recent, before = y[d > c - 28], y[d <= c - 28]
    return {'rows': len(y), 'recent_rate': float(recent.mean()), 'before_rate': float(before.mean()) if len(before) else None,
            'filled': filled}


def data_check(now, previous):
    dropped = [j for j in range(len(now['filled'])) if previous['filled'][j] > 0 and now['filled'][j] < .5 * previous['filled'][j]]
    reasons = []
    if now['rows'] < .8 * previous['rows']:
        reasons.append('rows')
    if now['before_rate'] is not None and now['recent_rate'] < .5 * now['before_rate']:
        reasons.append('recent_fraud_rate')
    if dropped:
        reasons.append(f'empty_columns:{len(dropped)}')
    return reasons


def judge():
    from gates import DAY, Y, DRAWS, SEED, day_counts, scores
    from training.evaluate import approve, approve_checks, policy_metrics
    rows = []
    for c in CUTOFFS:
        gate, future = np.arange(c + 1, c + 22), np.arange(c + 22, c + 43)
        weights = np.random.default_rng(SEED).multinomial(21, np.full(21, 1 / 21), size=DRAWS)
        w = (DAY >= gate[0]) & (DAY <= gate[-1])
        previous = profile('healthy', c - GAP)
        for fault in ('healthy', *FAULTS):
            reasons = data_check(profile(fault, c), previous)
            for seed in SEEDS:
                path = OUT / f'scores/candidate-{c}-{seed}.npy' if fault == 'healthy' else HERE / f'{fault}-{c}-{seed}.npy'
                new, old = scores(path, c), scores(OUT / f'scores/candidate-{c - GAP}-{seed}.npy', c - GAP)
                ga, gb, fa, fb = (day_counts(p, d) for p, d in ((new, gate), (old, gate), (new, future), (old, future)))
                low = float(np.quantile((weights @ (ga['top'] - gb['top'])) / (weights @ ga['fraud']), .025))
                point = float((ga['top'].sum() - gb['top'].sum()) / ga['fraud'].sum())
                a, b = policy_metrics(Y[w], new[w]), policy_metrics(Y[w], old[w])
                rows.append({'fault': fault, 'cutoff': c, 'seed': seed, 'gate_difference': point, 'low': low,
                             'always': True, 'team': approve(a, b)[0], 'point': point > 0, 'not_worse': low > -.01,
                             'better': low > 0, 'data_check': not reasons, 'data_reasons': reasons,
                             'team_failed': [k['name'] for k in approve_checks(a, b) if not k['passed']],
                             'future_new': float(fa['top'].sum() / fa['fraud'].sum()),
                             'future_old': float(fb['top'].sum() / fb['fraud'].sum())})
        print(c, 'done', flush=True)
    (OUT / 'faults.json').write_text(json.dumps(rows, indent=1))
    for fault in ('healthy', *FAULTS):
        part = [r for r in rows if r['fault'] == fault]
        print(fault, 'new', round(np.mean([r['future_new'] for r in part]), 4), 'old', round(np.mean([r['future_old'] for r in part]), 4),
              'worse than old', sum(r['future_new'] < r['future_old'] for r in part), '/', len(part),
              {k: sum(not r[k] for r in part) for k in ('team', 'point', 'not_worse', 'better', 'data_check')},
              {str(r['data_reasons']) for r in part})


if __name__ == '__main__':
    {'inputs': inputs, 'train': train, 'judge': judge}[sys.argv[1]]()
