"""Stage 1: for every training cutoff, fit the team FeatureBuilder on days 1..cutoff and store all days as float32.

Also stores what a feature-drift monitor would have seen: PSI of each of the 470 inputs per week, and how
many transactions belong to a customer key (uid) that the training period contained.
"""
import json
import sys
import time
from common import *
import numpy as np
from preprocessing.features import FeatureBuilder
from fraudops_drift_report import bin_edges

GOLD = OUT / 'gold'
MISSING_LAST = True


def feature_psi(base, cur):
    """Same formula as the monitor DAG (baseline deciles, +0.5 per bin); missing values are one extra bin."""
    values = []
    for j in range(base.shape[1]):
        b, c = base[:, j], cur[:, j]
        bm, cm = np.isnan(b), np.isnan(c)
        edges = bin_edges(b[~bm]) if (~bm).any() else np.array([-np.inf, np.inf])
        cb = np.r_[np.histogram(b[~bm], bins=edges)[0], bm.sum()]
        cc = np.r_[np.histogram(c[~cm], bins=edges)[0], cm.sum()]
        pb = (cb + .5) / (cb.sum() + .5 * len(cb))
        pc = (cc + .5) / (cc.sum() + .5 * len(cc))
        values.append(float(np.sum((pc - pb) * np.log(pc / pb))))
    return values


def main(cutoffs):
    s = load_silver()
    GOLD.mkdir(parents=True, exist_ok=True)
    days = s.day.to_numpy()
    if (np.diff(days) < 0).any():
        raise ValueError('Rows must be in time order')
    np.savez(OUT / 'labels.npz', day=days, fraud=s.isFraud.to_numpy().astype(np.int8),
             amount=s.TransactionAmt.to_numpy(dtype=np.float64), transaction_id=s.TransactionID.to_numpy())
    for c in cutoffs:
        if (OUT / f'features-{c}.json').exists():
            continue
        t = time.time()
        fb = FeatureBuilder().fit(s[s.day <= c])
        chunks = [fb.transform(s.iloc[a:a + 60000]).to_numpy(dtype=np.float32) for a in range(0, len(s), 60000)]
        X = np.concatenate(chunks)
        del chunks
        np.save(GOLD / f'{c}.npy', X)
        info = {'cutoff': c, 'features': fb.feature_names, 'psi': {}}
        known = ~np.isnan(X[:, fb.feature_names.index('uid_count')])
        info['known_customer_share_by_day'] = {int(d): float(known[days == d].mean()) for d in range(c + 1, 183)}
        for delay in DELAYS:
            if (c - cutoff(0, delay)) % 7 or not cutoff(0, delay) <= c <= cutoff(WEEKS - 1, delay):
                continue
            first = (c - cutoff(0, delay)) // 7
            base = X[(days > c) & (days < week_start(first))]
            info['psi'][str(delay)] = {k: feature_psi(base, X[(days >= week_start(k) - 7) & (days < week_start(k))])
                                       for k in range(first + 1, WEEKS)}
        (OUT / f'features-{c}.json').write_text(json.dumps(info))
        print(c, X.shape, round(time.time() - t, 1), 's', flush=True)


if __name__ == '__main__':
    default = sorted({cutoff(k, d) for d in DELAYS for k in range(WEEKS)}) + [101, 145]
    main([int(a) for a in sys.argv[1:]] or default)
