"""Exploratory tables for the write-up. Not used for the pre-registered decision; labelled as such in the document."""
import json
import sys
from common import *
import numpy as np
from analyze import FRAUD_DAY, Replay, BOOT_SEED, BOOTSTRAP
from scipy.stats import spearmanr


def main(delay):
    r = json.loads((OUT / f'result-{delay}.json').read_text())
    later = [p for p in r['pairs'] if p['week'] > p['model']]
    loss = np.array([p['fresh_recall'] - p['recall'] for p in later])
    first = {p['model']: p['confirmed_recall_71'] for p in later if p['week'] == p['model'] + 1}
    signals = {name: np.array([p[name] for p in later]) for name in
               ('psi_amount', 'psi_score', 'psi_decision_band', 'feature_share')}
    signals['confirmed_recall_drop'] = np.array([first[p['model']] - p['confirmed_recall_71'] for p in later])
    signals['weeks_since_training'] = np.array([p['age'] for p in later])
    out = {'delay': delay, 'pairs': len(later), 'signals': {}}
    for name, v in signals.items():
        out['signals'][name] = {'spearman_with_loss': round(float(spearmanr(v, loss)[0]), 3), 'max': round(float(v.max()), 4),
                                'median': round(float(np.median(v)), 4)}
    # policy pairs that the protocol did not list
    replays = [Replay(delay, s) for s in SEEDS]
    daily = {p: np.mean([[x.cells[(j, k)]['caught'] for k, j in enumerate(x.schedule(p))] for x in replays], axis=0).ravel()
             for p in ('every_4', 'every_2', 'recall', 'labels')}
    draw = np.random.default_rng(BOOT_SEED).integers(0, 91, (BOOTSTRAP, 91))
    base = FRAUD_DAY.ravel()[draw].sum(1)
    for a, b in (('recall', 'every_4'), ('every_2', 'every_4')):
        g = (daily[a] - daily[b])[draw].sum(1) / base
        out[f'{a}-{b}'] = [round(float(x) * 100, 2) for x in ((daily[a] - daily[b]).sum() / FRAUD_DAY.sum(), *np.quantile(g, [.025, .975]))]
    print(json.dumps(out, indent=1))
    (OUT / f'explore-{delay}.json').write_text(json.dumps(out, indent=1))


for d in [int(a) for a in sys.argv[1:]]:
    main(d)
