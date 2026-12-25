"""Stage 2: train the team LightGBM candidate for every cutoff and seed, and score every later day.

Four workers with one thread each finish sooner than one model with four threads. Finished models are skipped,
so the script can be stopped and started again.
"""
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from common import *
import numpy as np

SCORES, MODELS = OUT / 'scores', OUT / 'models'


def fit(job):
    kind, c, seed = job
    target = SCORES / f'{kind}-{c}-{seed}.npy'
    if target.exists():
        return job, 0
    import lightgbm as lgb
    from training.candidates import make_candidate
    data = np.load(OUT / 'labels.npz')
    day, y = data['day'], data['fraud'].astype(int)
    while not (OUT / f'features-{c}.json').exists():  # written after the matrix, so the matrix is complete
        time.sleep(5)
    X = np.load(OUT / 'gold' / f'{c}.npy', mmap_mode='r')
    n = int((day <= c).sum())
    weight = float((y[:n] == 0).sum() / (y[:n] == 1).sum())
    t = time.time()
    if kind == 'candidate':
        model = make_candidate('lightgbm', weight, seed)
        model.set_params(n_jobs=1)
    else:  # v1 settings, only for the reproduction check
        model = lgb.LGBMClassifier(n_estimators=800, learning_rate=0.05, num_leaves=127, max_depth=-1, subsample=0.8,
                                   subsample_freq=1, colsample_bytree=0.5, min_child_samples=50,
                                   scale_pos_weight=weight, random_state=seed, n_jobs=1, verbose=-1)
    model.fit(X[:n], y[:n])
    seconds = time.time() - t
    model.booster_.save_model(str(MODELS / f'{kind}-{c}-{seed}.txt'))
    scores = model.predict_proba(X[n:])[:, 1]
    (OUT / 'fit').mkdir(exist_ok=True)
    (OUT / 'fit' / f'{kind}-{c}-{seed}.json').write_text(json.dumps(
        {'kind': kind, 'cutoff': c, 'seed': seed, 'rows': n, 'fraud': int(y[:n].sum()), 'seconds': round(seconds, 1),
         'params': model.get_params(), 'gain': model.booster_.feature_importance('gain').tolist()}, default=str))
    np.save(target, scores)
    return job, seconds


if __name__ == '__main__':
    SCORES.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    main_cuts = [cutoff(k, 28) for k in range(WEEKS)]
    rest = [c for c in sorted({cutoff(k, d) for d in DELAYS for k in range(WEEKS)}) if c not in main_cuts]
    jobs = [('v1', 101, 42), ('candidate', 145, 42)]
    jobs += [('candidate', c, seed) for group in (main_cuts, rest) for c in group for seed in SEEDS]
    if len(sys.argv) > 1:
        jobs = jobs[:int(sys.argv[1])]
    with ProcessPoolExecutor(4) as pool:
        for job, seconds in pool.map(fit, jobs):
            print(*job, round(seconds), 's', flush=True)
