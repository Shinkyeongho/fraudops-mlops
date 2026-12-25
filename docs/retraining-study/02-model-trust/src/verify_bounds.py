"""Second check, part 2: every 95% lower bound behind the approval decisions (C and D), and the data check rebuilt from
the raw labels and columns. Shares no code with gates.py or faults.py. Uses its own random draws."""
import json
import numpy as np
import pandas as pd
from paths import OUT

labels = np.load(f'{OUT}/labels.npz')
day, fraud = labels['day'].astype(int), labels['fraud'].astype(int)
rng = np.random.default_rng(20261223)
cache = {}


def score(path, end):
    if path not in cache:
        cache[path] = (np.load(f'{OUT}/{path}.npy'), end)
    return cache[path][0]


def daily_hits(path, end, days):
    """Fraud caught per day inside the highest 1.93% of the window."""
    s = pd.Series(score(path, end))
    d = day[day > end]
    inside = (d >= days[0]) & (d <= days[-1])
    s, d, y = s[inside], d[inside], fraud[day > end][inside]
    top = s.rank(method='first', ascending=False) <= round(1132 / 58731 * len(s))
    return np.array([(top.to_numpy() & (y == 1) & (d == k)).sum() for k in days]), np.array([y[d == k].sum() for k in days])


def bound(new, end, old, old_end):
    days = np.arange(end + 1, end + 22)
    a, total = daily_hits(new, end, days)
    b, _ = daily_hits(old, old_end, days)
    pick = rng.integers(0, 21, (10000, 21))
    return np.quantile((a - b)[pick].sum(1) / total[pick].sum(1), .025)


worst, flips, n = 0, [], 0
jobs = [(r, f"scores/candidate-{r['new']}-{r['seed']}", r['new'], r['gap']) for r in json.load(open(f'{OUT}/gates-c.json'))['pairs']]
faults = json.load(open(f'{OUT}/faults.json'))
jobs += [(r, f"scores/candidate-{r['cutoff']}-{r['seed']}" if r['fault'] == 'healthy' else f"faults/{r['fault']}-{r['cutoff']}-{r['seed']}",
          r['cutoff'], 28) for r in faults]
for r, new, end, gap in jobs:
    low = bound(new, end, f"scores/candidate-{end - gap}-{r['seed']}", end - gap)
    worst = max(worst, abs(low - r['low'])); n += 1
    for name, limit in (('not_worse', -.01), ('better', 0)):
        if (low > limit) != r[name]:
            flips.append((name, new, gap, round(low, 5), round(r['low'], 5)))
print('lower bounds', n, 'largest difference', round(worst, 5), 'changed decisions', len(flips), flips)

wrong = 0
for r in faults:
    c, before = r['cutoff'], r['cutoff'] - 28
    rows, y, d = (day <= c), fraud.copy(), day
    if r['fault'] == 'unconfirmed_labels':
        y[d > c - 28] = 0
    if r['fault'] == 'partial_load':
        rows &= d > c - 14
    reasons = []
    if rows.sum() < .8 * (d <= before).sum():
        reasons.append('rows')
    early = rows & (d <= c - 28)
    if early.any() and y[rows & (d > c - 28)].mean() < .5 * y[early].mean():
        reasons.append('recent_fraud_rate')
    # The third reason (emptied columns) needs the 470 built features and is not rebuilt here.
    wrong += [x for x in r['data_reasons'] if not x.startswith('empty_columns')] != reasons
print('row-count and fraud-rate reasons', len(faults), 'different', wrong)
