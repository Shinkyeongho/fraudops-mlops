"""Second check: recompute the published numbers from the raw CSV and the saved scores with separate code.

Nothing from analyze.py or the team DAG is imported here. Differences are listed; the script fails if any is found.
"""
import json
import sys
from pathlib import Path
import os
import numpy as np
import pandas as pd

WORK = Path(__file__).resolve().parents[2] / 'work'
OUT = Path(os.environ.get('EXP_OUT', WORK / 'out'))
RAW = Path(os.environ.get('IEEE_RAW', WORK / 'raw'))
raw = pd.read_csv(RAW / 'train_transaction.csv', usecols=['TransactionID', 'TransactionDT', 'TransactionAmt', 'isFraud'])
raw = raw.sort_values(['TransactionDT', 'TransactionID'], kind='stable').reset_index(drop=True)
raw['day'] = raw.TransactionDT // 86400
stored = np.load(OUT / 'labels.npz')
problems = []


def expect(name, got, want, tolerance=0.0):
    if abs(got - want) > tolerance:
        problems.append((name, got, want))


# The row order behind the saved scores must be the raw order, or every number below is meaningless.
expect('rows', len(raw), len(stored['day']))
expect('transaction ids', int((raw.TransactionID.to_numpy() != stored['transaction_id']).sum()), 0)
expect('days', int((raw.day.to_numpy() != stored['day']).sum()), 0)
expect('labels', int((raw.isFraud.to_numpy() != stored['fraud']).sum()), 0)


def population_stability(base, cur, inner):
    """Share per bin with half a count added, written with searchsorted instead of a histogram."""
    n = len(inner) + 1
    b = np.bincount(np.searchsorted(inner, base, side='right'), minlength=n) + .5
    c = np.bincount(np.searchsorted(inner, cur, side='right'), minlength=n) + .5
    b, c = b / b.sum(), c / c.sum()
    return float(((c - b) * (np.log(c) - np.log(b))).sum())


def check(delay):
    result = json.loads((OUT / f'result-{delay}.json').read_text())
    first_day = [91 + 7 * k for k in range(13)]
    ends = [d - 1 - delay for d in first_day]
    assert ends == result['cutoffs']
    frames = {}
    for seed in (42, 11, 101):
        f = raw[['day', 'TransactionAmt', 'isFraud']].copy()
        for j, end in enumerate(ends):
            f.loc[f.day > end, j] = np.load(OUT / 'scores' / f'candidate-{end}-{seed}.npy')
        frames[seed] = f
    drift = {j: json.loads((OUT / f'features-{end}.json').read_text())['psi'][str(delay)] for j, end in enumerate(ends)}

    def recall71(f, j, last):
        x = f[(f.day > last - 7) & (f.day <= last) & (f.isFraud == 1)]
        return (x[j] >= .71).mean()

    def wants(policy, f, j, k):
        if policy in ('every_4', 'every_2'):
            return k in (range(4, 13, 4) if policy == 'every_4' else range(2, 13, 2))
        if policy == 'labels':
            return ((f.day > ends[j]) & (f.day <= ends[k])).sum() >= 10_000 and f[f.day <= ends[k]].isFraud.sum() >= 300
        if policy == 'psi':
            before = f[(f.day > ends[j]) & (f.day < first_day[j])]
            last = f[(f.day >= first_day[k] - 7) & (f.day < first_day[k])]
            deciles = lambda x: np.unique(np.quantile(x, np.arange(1, 10) / 10))
            return max(population_stability(before.TransactionAmt, last.TransactionAmt, deciles(before.TransactionAmt)),
                       population_stability(before[j], last[j], deciles(before[j])),
                       population_stability(before[j], last[j], np.array([.51, .71, .81]))) >= .1
        if policy == 'feature_psi':
            values = drift[j][str(k)]
            return sum(v >= .1 for v in values) >= .5 * len(values)
        if policy == 'recall':
            return ends[k] >= ends[j] + 14 and recall71(f, j, ends[j] + 7) - recall71(f, j, ends[k]) >= .05
        return False

    daily = {}
    fraud_by_day = raw[(raw.isFraud == 1) & raw.day.between(91, 181)].groupby('day').size()
    for policy, entry in result['policies'].items():
        caught_days = []
        for seed, reported in zip((42, 11, 101), entry['seeds']):
            f, serving, weeks, parts = frames[seed], 0, [], []
            for k in range(13):
                if k and wants(policy, f, serving, k):
                    serving = k
                    weeks.append(k)
                week = f[(f.day >= first_day[k]) & (f.day < first_day[k] + 7)][['day', 'isFraud', 'TransactionAmt']].copy()
                week['p'] = f[serving]
                week['alert'] = week.p.rank(method='first', ascending=False) <= round(1132 / 58731 * len(week))
                parts.append(week)
            x = pd.concat(parts)
            y = x.isFraud == 1
            name = f'{delay}/{policy}/{seed}/'
            if weeks != reported['retrain_weeks']:
                problems.append((name + 'weeks', weeks, reported['retrain_weeks']))
            expect(name + 'recall', x.alert[y].mean(), reported['recall'], 1e-12)
            expect(name + 'recall_71', (x.p[y] >= .71).mean(), reported['recall_71'], 1e-12)
            expect(name + 'recall_81', (x.p[y] >= .81).mean(), reported['recall_81'], 1e-12)
            expect(name + 'blocked_normal', int((x.p[~y] >= .81).sum()), reported['blocked_normal'])
            caught_days.append(x[x.alert & y].groupby('day').size().reindex(fraud_by_day.index, fill_value=0))
        daily[policy] = sum(caught_days) / 3
        expect(f'{delay}/{policy}/mean recall', daily[policy].sum() / fraud_by_day.sum(), entry['mean']['recall'], 1e-12)
    # Bootstrap again with day weights and another random stream; only Monte Carlo error may remain.
    weights = np.random.default_rng(7).multinomial(91, np.full(91, 1 / 91), size=10_000)
    total = weights @ fraud_by_day.to_numpy()
    for policy, entry in result['policies'].items():
        for other, key in (('none', 'versus_none'), ('labels', 'versus_weekly'), (result['best'], 'versus_best')):
            gap = weights @ (daily[policy] - daily[other]).to_numpy() / total
            low, high = np.quantile(gap, [.025, .975])
            expect(f'{delay}/{policy}/{key} low', low, entry[key]['low'], .0015)
            expect(f'{delay}/{policy}/{key} high', high, entry[key]['high'], .0015)
    print(delay, 'checked', len(result['policies']), 'policies x 3 seeds')


for d in [int(a) for a in sys.argv[1:]] or (28, 14, 56):
    check(d)
print('differences:', len(problems))
for p in problems[:40]:
    print(p)
sys.exit(bool(problems))
