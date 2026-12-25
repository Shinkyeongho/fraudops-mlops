"""Stage 3: replay every policy week by week, compare them, and write results.json.

Python index: week k (0..12) starts on day 91 + 7k. Model j is the one trained when week j starts, on every
transaction whose label is confirmed then. A schedule says which model j <= k serves week k.
"""
import itertools
import json
import sys
from common import *
import numpy as np
from sklearn.metrics import average_precision_score
from config import RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS
from fraudops_drift_report import (BANDS, DEFAULT_MINIMUM_RECALL_FRAUD, DEFAULT_MINIMUM_ROWS, PSI_CAUTION, band_edges, psi)

AUTH, BLOCK = 0.71, 0.81
POINTS = {'signal': 51, 'auth': 71, 'block': 81}
FEATURE_SHARE = 0.5      # Evidently default drift_share
RECALL_DROP = 0.05
BOOTSTRAP, BOOT_SEED = 10_000, 20261223
data = np.load(OUT / 'labels.npz')
DAY, FRAUD, AMOUNT = data['day'].astype(int), data['fraud'].astype(bool), data['amount']


class Replay:
    def __init__(self, delay, seed):
        self.delay, self.seed = delay, seed
        self.cut = [cutoff(k, delay) for k in range(WEEKS)]
        self.scores = {}
        for j, c in enumerate(self.cut):
            full = np.full(len(DAY), np.nan)
            full[DAY > c] = np.load(OUT / 'scores' / f'candidate-{c}-{seed}.npy')
            self.scores[j] = full
        self.features = [json.loads((OUT / f'features-{c}.json').read_text())['psi'][str(delay)] for c in self.cut]
        self.cells = {(j, k): self.cell(j, k) for j in range(WEEKS) for k in range(j, WEEKS)}

    def cell(self, j, k):
        """What model j achieves in week k."""
        rows = np.flatnonzero((DAY >= week_start(k)) & (DAY < week_start(k) + 7))
        p, y, d, amount = self.scores[j][rows], FRAUD[rows], DAY[rows] - week_start(k), AMOUNT[rows]
        alert = np.zeros(len(rows), bool)
        alert[np.argsort(-p, kind='stable')[:round(ALERT_RATE * len(rows))]] = True
        per_day = lambda mask: np.bincount(d[mask], minlength=7)
        return {'caught': per_day(alert & y), 'caught_amount': float(amount[alert & y].sum()),
                'auth': per_day((p >= AUTH) & y), 'block': per_day((p >= BLOCK) & y),
                'blocked_normal': per_day((p >= BLOCK) & ~y), 'auth_rows': int((p >= AUTH).sum()),
                'ap': float(average_precision_score(y, p))}

    def window(self, j, first, last):
        return self.scores[j][(DAY >= first) & (DAY <= last)]

    def psi_signals(self, j, k):
        """The three PSI values of the monitor DAG when week k starts and model j is serving."""
        base = (DAY > self.cut[j]) & (DAY < week_start(j))
        cur = (DAY >= week_start(k) - 7) & (DAY < week_start(k))
        assert min(base.sum(), cur.sum()) >= DEFAULT_MINIMUM_ROWS
        s = self.scores[j]
        return {'amount': psi(AMOUNT[base], AMOUNT[cur]), 'score': psi(s[base], s[cur]),
                'decision_band': psi(s[base], s[cur], band_edges(POINTS))}

    def confirmed_recall(self, j, k):
        """71-point recall of model j in the last seven confirmed days when week k starts."""
        rows = (DAY > self.cut[k] - 7) & (DAY <= self.cut[k]) & FRAUD
        assert self.cut[k] - 7 >= self.cut[j] and rows.sum() >= DEFAULT_MINIMUM_RECALL_FRAUD
        return float((self.scores[j][rows] >= AUTH).mean())

    def decide(self, policy, j, k):
        if policy == 'none':
            return False
        if policy in ('every_4', 'every_2'):
            return k % int(policy[-1]) == 0
        if policy == 'labels':
            new = (DAY > self.cut[j]) & (DAY <= self.cut[k])
            return new.sum() >= RETRAIN_MIN_NEW_LABELS and FRAUD[DAY <= self.cut[k]].sum() >= RETRAIN_MIN_NEW_FRAUD
        if policy == 'psi':
            return max(self.psi_signals(j, k).values()) >= PSI_CAUTION
        if policy == 'feature_psi':
            return np.mean(np.array(self.features[j][str(k)]) >= PSI_CAUTION) >= FEATURE_SHARE
        if policy == 'recall':
            # The first confirmed week of model j is known when week j + 1 starts.
            return k > j + 1 and self.confirmed_recall(j, j + 1) - self.confirmed_recall(j, k) >= RECALL_DROP
        raise ValueError(policy)

    def schedule(self, policy):
        use = [0]
        for k in range(1, WEEKS):
            use.append(k if self.decide(policy, use[-1], k) else use[-1])
        return use


POLICIES = ('none', 'every_4', 'every_2', 'labels', 'psi', 'feature_psi', 'recall')
FRAUD_DAY = np.array([[int(FRAUD[DAY == week_start(k) + d].sum()) for d in range(7)] for k in range(WEEKS)])


def summarize(replay, use):
    cells = [replay.cells[(j, k)] for k, j in enumerate(use)]
    total = FRAUD_DAY.sum()
    return {'retrain_weeks': [k for k in range(1, WEEKS) if use[k] != use[k - 1]],
            'retrainings': sum(use[k] != use[k - 1] for k in range(1, WEEKS)),
            'caught': int(sum(c['caught'].sum() for c in cells)),
            'recall': float(sum(c['caught'].sum() for c in cells) / total),
            'recall_71': float(sum(c['auth'].sum() for c in cells) / total),
            'recall_81': float(sum(c['block'].sum() for c in cells) / total),
            'blocked_normal': int(sum(c['blocked_normal'].sum() for c in cells)),
            'caught_amount': float(sum(c['caught_amount'] for c in cells)),
            'mean_weekly_ap': float(np.mean([c['ap'] for c in cells]))}


def run(delay):
    replays = [Replay(delay, seed) for seed in SEEDS]
    result = {'delay': delay, 'cutoffs': replays[0].cut, 'policies': {}}
    daily = {}
    for policy in POLICIES:
        uses = [r.schedule(policy) for r in replays]
        seeds = [summarize(r, use) for r, use in zip(replays, uses)]
        daily[policy] = np.mean([[r.cells[(j, k)]['caught'] for k, j in enumerate(use)]
                                 for r, use in zip(replays, uses)], axis=0).ravel()
        mean = {key: float(np.mean([s[key] for s in seeds])) for key in seeds[0] if key != 'retrain_weeks'}
        result['policies'][policy] = {'mean': mean, 'seeds': seeds}
    # Paired bootstrap over the 91 days, on the seed average.
    rng = np.random.default_rng(BOOT_SEED)
    draw = rng.integers(0, FRAUD_DAY.size, (BOOTSTRAP, FRAUD_DAY.size))
    denominator = FRAUD_DAY.ravel()[draw].sum(axis=1)
    boot = {p: daily[p][draw].sum(axis=1) / denominator for p in POLICIES}
    interval = lambda a, b: {'difference': float((daily[a].sum() - daily[b].sum()) / FRAUD_DAY.sum()),
                             'low': float(np.quantile(boot[a] - boot[b], .025)),
                             'high': float(np.quantile(boot[a] - boot[b], .975))}
    best = max(POLICIES, key=lambda p: result['policies'][p]['mean']['recall'])
    for p in POLICIES:
        entry = result['policies'][p]
        entry['recall_interval'] = [float(np.quantile(boot[p], q)) for q in (.025, .975)]
        entry['versus_none'], entry['versus_weekly'] = interval(p, 'none'), interval(p, 'labels')
        entry['versus_best'] = interval(p, best)
    close = [p for p in POLICIES if result['policies'][p]['versus_best']['low'] <= 0 <= result['policies'][p]['versus_best']['high']]
    result['best'], result['not_distinguishable_from_best'] = best, close
    result['recommended'] = min(close, key=lambda p: result['policies'][p]['mean']['retrainings'])
    # Every possible schedule: 2^12 choices of weeks.
    caught = np.mean([[[r.cells[(j, k)]['caught'].sum() if j <= k else 0 for k in range(WEEKS)] for j in range(WEEKS)]
                      for r in replays], axis=0)
    by_count = {}
    for choice in itertools.product((0, 1), repeat=WEEKS - 1):
        use, value = 0, caught[0][0]
        for k, retrain in enumerate(choice, 1):
            use = k if retrain else use
            value += caught[use][k]
        by_count.setdefault(sum(choice), []).append((value / FRAUD_DAY.sum(), [k for k, c in enumerate(choice, 1) if c]))
    result['all_schedules'] = {n: {'best': max(v)[0], 'best_weeks': max(v)[1], 'median': float(np.median([x[0] for x in v])),
                                   'worst': min(v)[0], 'schedules': len(v)} for n, v in sorted(by_count.items())}
    # Signals and loss for every pair of model and later week.
    pairs = []
    known = [json.loads((OUT / f'features-{c}.json').read_text())['known_customer_share_by_day'] for c in replays[0].cut]
    for j in range(WEEKS):
        for k in range(j, WEEKS):
            row = {'model': j, 'week': k, 'age': k - j,
                   'recall': float(np.mean([r.cells[(j, k)]['caught'].sum() for r in replays]) / FRAUD_DAY[k].sum()),
                   'fresh_recall': float(np.mean([r.cells[(k, k)]['caught'].sum() for r in replays]) / FRAUD_DAY[k].sum()),
                   'fraud': int(FRAUD_DAY[k].sum()),
                   'known_customers': float(np.mean([known[j][str(week_start(k) + d)] for d in range(7)]))}
            if k > j:
                signals = [r.psi_signals(j, k) for r in replays]
                row.update({f'psi_{name}': float(np.mean([s[name] for s in signals])) for name in signals[0]})
                row['feature_share'] = float(np.mean(np.array(replays[0].features[j][str(k)]) >= PSI_CAUTION))
                row['confirmed_recall_71'] = float(np.mean([r.confirmed_recall(j, k) for r in replays]))
            pairs.append(row)
    result['pairs'] = pairs
    return result


if __name__ == '__main__':
    delays = [int(a) for a in sys.argv[1:]] or DELAYS
    for delay in delays:
        result = run(delay)
        (OUT / f'result-{delay}.json').write_text(json.dumps(result, indent=1))
        print('delay', delay, 'best', result['best'], 'recommended', result['recommended'], result['not_distinguishable_from_best'])
        for p, e in result['policies'].items():
            m, n = e['mean'], e['versus_none']
            print(f"{p:12s} n={m['retrainings']:4.1f} recall={m['recall']:.4f} vs none {n['difference']:+.4f} [{n['low']:+.4f},{n['high']:+.4f}]"
                  f" r71={m['recall_71']:.4f} r81={m['recall_81']:.4f} blocked={m['blocked_normal']:.0f} ap={m['mean_weekly_ap']:.4f}",
                  [s['retrain_weeks'] for s in e['seeds']])
