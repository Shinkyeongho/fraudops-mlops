"""Second check of the input-drift share: rebuild it from the stored inputs with pandas.cut instead of prepare.py."""
import json
import os
import sys
from pathlib import Path
import numpy as np
import pandas as pd

OUT = Path(os.environ.get('EXP_OUT', Path(__file__).resolve().parents[2] / 'work/out'))
day = np.load(OUT / 'labels.npz')['day']
worst = 0.0
for cut, delay, week in ((62, 28, 6), (62, 28, 12), (34, 56, 6), (104, 14, 9)):
    info = json.loads((OUT / f'features-{cut}.json').read_text())
    first = (cut - (90 - delay)) // 7
    X = np.load(OUT / 'gold' / f'{cut}.npy', mmap_mode='r')
    base = X[(day > cut) & (day < 91 + 7 * first)]
    now = X[(day >= 84 + 7 * week) & (day < 91 + 7 * week)]
    mine = []
    for j in range(X.shape[1]):
        b, c = pd.Series(base[:, j]), pd.Series(now[:, j])
        inner = np.unique(b.dropna().quantile(np.arange(1, 10) / 10)) if b.notna().any() else np.array([])
        edges = np.r_[-np.inf, inner, np.inf]
        tally = lambda s: np.r_[pd.cut(s, edges, right=False).value_counts(sort=False).to_numpy(), s.isna().sum()] + .5
        pb, pc = tally(b), tally(c)
        pb, pc = pb / pb.sum(), pc / pc.sum()
        mine.append(((pc - pb) * np.log(pc / pb)).sum())
    stored = np.array(info['psi'][str(delay)][str(week)])
    gap = np.abs(np.array(mine) - stored).max()
    worst = max(worst, gap)
    print(cut, delay, week, 'share', round(float((np.array(mine) >= .1).mean()), 4), 'stored', round(float((stored >= .1).mean()), 4), 'largest PSI gap', float(gap))
sys.exit(worst > 1e-6)
