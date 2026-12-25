"""Experiments B, C and E: how stable is an approval, which approval rule foresees the next three weeks,
and what happens when training and serving build customer keys differently? Usage: gates.py b c e, then faults.py judge, then gates.py f"""
import json
import sys
from paths import *
import numpy as np
from training.evaluate import approve, approve_checks, policy_metrics

data = np.load(OUT / 'labels.npz')
DAY, Y = data['day'].astype(int), data['fraud'].astype(int)
DRAWS, SEED = 10_000, 20261223
CUTS = sorted({cutoff(k, d) for d in DELAYS for k in range(WEEKS)})


def scores(path, end):
    full = np.full(len(DAY), np.nan)
    full[DAY > end] = np.load(path)
    return full


def day_counts(p, days):
    """Per day: fraud caught and transactions sent at 71 and 81 points, and fraud in the top 1.93% of the window."""
    rows = np.flatnonzero((DAY >= days[0]) & (DAY <= days[-1]))
    s, y, d = p[rows], Y[rows], DAY[rows] - days[0]
    top = np.zeros(len(rows), bool)
    top[np.argsort(-s, kind='stable')[:round(ALERT_RATE * len(rows))]] = True
    count = lambda mask: np.bincount(d[mask], minlength=len(days)).astype(float)
    return {'fraud': count(y == 1), 'rows': count(np.ones(len(rows), bool)), 'top': count(top & (y == 1)),
            'auth_tp': count((s >= .71) & (y == 1)), 'block_tp': count((s >= .81) & (y == 1)), 'block': count(s >= .81)}


def ap_bootstrap(p, days, weights):
    """Average precision for many day-weight vectors, from one global ranking."""
    rows = np.flatnonzero((DAY >= days[0]) & (DAY <= days[-1]))
    order = np.argsort(-p[rows], kind='stable')
    y, d = Y[rows][order], DAY[rows][order] - days[0]
    out = np.empty(len(weights))
    for i, w in enumerate(weights):
        row_weight = w[d].astype(float)
        tp = np.cumsum(row_weight * y)
        seen = np.cumsum(row_weight)
        out[i] = np.sum(np.divide(tp, seen, out=np.zeros_like(tp), where=seen > 0) * row_weight * y) / tp[-1]
    return out


def stability(candidate, champion, days, draws=DRAWS):
    """Share of day resamples in which each of the five team conditions passes."""
    from config import (APPROVE_MAX_BLOCK_RATE_CHANGE, APPROVE_MAX_PRECISION_DROP, APPROVE_MAX_RECALL_DROP,
                        APPROVE_MIN_PR_AUC_GAIN)
    weights = np.random.default_rng(SEED).multinomial(len(days), np.full(len(days), 1 / len(days)), size=draws)
    a, b = day_counts(candidate, days), day_counts(champion, days)
    total = lambda c, k: weights @ c[k]
    recall = lambda c, k: total(c, k) / total(c, 'fraud')
    gain = ap_bootstrap(candidate, days, weights) - ap_bootstrap(champion, days, weights)
    r81, r71 = recall(a, 'block_tp') - recall(b, 'block_tp'), recall(a, 'auth_tp') - recall(b, 'auth_tp')
    drop = total(b, 'block_tp') / total(b, 'block') - total(a, 'block_tp') / total(a, 'block')
    change = np.abs(total(a, 'block') / total(b, 'block') - 1)
    passes = {'ap_gain': gain >= APPROVE_MIN_PR_AUC_GAIN, 'recall_81': r81 >= -APPROVE_MAX_RECALL_DROP,
              'recall_71': r71 >= -APPROVE_MAX_RECALL_DROP, 'precision_81': drop <= APPROVE_MAX_PRECISION_DROP,
              'block_rate': change <= APPROVE_MAX_BLOCK_RATE_CHANGE}
    values = {'ap_gain': gain, 'recall_81': r81, 'recall_71': r71, 'precision_81': -drop, 'block_rate': change}
    return {'pass_all': float(np.mean(np.all(list(passes.values()), axis=0))),
            'conditions': {k: {'pass': float(v.mean()), 'low': float(np.quantile(values[k], .025)),
                               'high': float(np.quantile(values[k], .975))} for k, v in passes.items()}}


def aligned_cuts(new, old):
    """Cut-offs that send as many transactions of the new model to 71+ and 81+ as the old model sends. No labels used."""
    ranked = np.sort(new)[::-1]
    cuts = []
    for point in (.71, .81):
        n = int((old >= point).sum())
        cuts.append(ranked[n - 1] if n else np.inf)
    return cuts


def five(y, p, q, cuts):
    """The team's five conditions with the new model read at its own cut-offs. Order as in approve_checks()."""
    from sklearn.metrics import average_precision_score
    fraud = y == 1
    def at(score, cut):
        hit = score >= cut
        return hit.mean(), (hit & fraud).sum() / max(hit.sum(), 1), (hit & fraud).sum() / fraud.sum()
    new71, new81, old71, old81 = at(p, cuts[0]), at(p, cuts[1]), at(q, .71), at(q, .81)
    return [bool(v) for v in (average_precision_score(y, p) - average_precision_score(y, q) >= .005, new81[2] >= old81[2],
                              new71[2] >= old71[2], old81[1] - new81[1] <= .02, abs(new81[0] - old81[0]) / old81[0] <= .30)]


def experiment_f():
    """Does the verdict still flip once the score scales are aligned?"""
    v1 = scores(OUT / 'scores/v1-101-42.npy', 101)
    choose, judge = (DAY >= 146) & (DAY <= 161), (DAY >= 162) & (DAY <= 182)
    result = {'versions': {}, 'pairs': [], 'faults': []}
    for kind in ('xgboost', 'lightgbm'):
        for rule in ('text', 'missing'):
            for seed in SEEDS:
                p = scores(OUT / f'versions/{kind}-{rule}-{seed}.npy', 145)
                cuts = aligned_cuts(p[choose], v1[choose])
                y = Y[judge]
                result['versions'][f'{kind}/{rule}/{seed}'] = {
                    'cuts': [float(c) for c in cuts], 'checks': five(y, p[judge], v1[judge], cuts),
                    'fixed_checks': five(y, p[judge], v1[judge], (.71, .81)),
                    'missed': int(((p[judge] < cuts[0]) & (y == 1)).sum()), 'sent': int((p[judge] >= cuts[0]).sum()),
                    'blocked_normal': int(((p[judge] >= cuts[1]) & (y == 0)).sum())}
                r = result['versions'][f'{kind}/{rule}/{seed}']
                # Added after seeing that the cuts of days 146-161 reject all twelve: equal counts inside the judged window.
                cuts = aligned_cuts(p[judge], v1[judge])
                r['same_window'] = {'checks': five(y, p[judge], v1[judge], cuts), 'missed': int(((p[judge] < cuts[0]) & (y == 1)).sum()),
                                    'blocked_normal': int(((p[judge] >= cuts[1]) & (y == 0)).sum())}
                print(kind, rule, seed, 'fixed', all(r['fixed_checks']), 'aligned', all(r['checks']), r['cuts'], r['missed'], r['blocked_normal'], flush=True)
    def compare(path, new_end, seed, gap):
        w = (DAY > new_end) & (DAY <= new_end + 21)
        p, q = scores(path, new_end)[w], scores(OUT / f'scores/candidate-{new_end - gap}-{seed}.npy', new_end - gap)[w]
        return five(Y[w], p, q, aligned_cuts(p, q))
    for r in json.loads((OUT / 'gates-c.json').read_text())['pairs']:
        checks = compare(OUT / f"scores/candidate-{r['new']}-{r['seed']}.npy", r['new'], r['seed'], r['gap'])
        result['pairs'].append({k: r[k] for k in ('new', 'gap', 'seed', 'team', 'future_new', 'future_old')} | {'checks': checks, 'aligned': all(checks)})
    for r in json.loads((OUT / 'faults.json').read_text()) if (OUT / 'faults.json').exists() else []:
        path = OUT / f"scores/candidate-{r['cutoff']}-{r['seed']}.npy" if r['fault'] == 'healthy' else OUT / f"faults/{r['fault']}-{r['cutoff']}-{r['seed']}.npy"
        checks = compare(path, r['cutoff'], r['seed'], 28)
        result['faults'].append({k: r[k] for k in ('fault', 'cutoff', 'seed', 'team', 'future_new', 'future_old')} | {'checks': checks, 'aligned': all(checks)})
    blocked = [r for r in result['pairs'] if not r['team']]
    print('pairs: aligned rejects', sum(not r['aligned'] for r in result['pairs']), 'of', len(result['pairs']),
          '| team rejected', len(blocked), 'of which aligned accepts', sum(r['aligned'] for r in blocked))
    for fault in dict.fromkeys(r['fault'] for r in result['faults']):
        part = [r for r in result['faults'] if r['fault'] == fault]
        print(fault, 'team stops', sum(not r['team'] for r in part), 'aligned stops', sum(not r['aligned'] for r in part), 'of', len(part))
    return result


def experiment_b():
    days = np.arange(162, 183)
    window = (DAY >= 162) & (DAY <= 182)
    v1 = scores(OUT / 'scores/v1-101-42.npy', 101)
    reference = policy_metrics(Y[window], v1[window])
    print('v1', round(reference['pr_auc'], 4), int((v1[window] >= .71).sum()),
          round(float(day_counts(v1, days)['top'].sum() / Y[window].sum()), 4), flush=True)
    results = {}
    for kind in ('xgboost', 'lightgbm'):
        for rule in ('text', 'missing'):
            for seed in SEEDS:
                p = scores(OUT / f'versions/{kind}-{rule}-{seed}.npy', 145)
                m = policy_metrics(Y[window], p[window])
                hit = p[window] >= .71
                results[f'{kind}/{rule}/{seed}'] = {
                    'ap': m['pr_auc'], 'missed_71': int((~hit & (Y[window] == 1)).sum()),
                    'blocked_normal': int(((p[window] >= .81) & (Y[window] == 0)).sum()),
                    # Descriptive only: ranking quality at a fixed review budget, next to how many rows reach 71 points.
                    'sent_71': int(hit.sum()), 'recall_top': float(day_counts(p, days)['top'].sum() / Y[window].sum()),
                    'approved': approve(m, reference)[0], 'checks': approve_checks(m, reference),
                    'stability': stability(p, v1, days)}
                r = results[f'{kind}/{rule}/{seed}']
                print(kind, rule, seed, round(r['ap'], 4), r['missed_71'], r['blocked_normal'], r['approved'],
                      round(r['stability']['pass_all'], 3), flush=True)
    return results


def experiment_c():
    cache = {}
    def load(c, seed):
        if (c, seed) not in cache:
            cache[c, seed] = scores(OUT / f'scores/candidate-{c}-{seed}.npy', c)
        return cache[c, seed]
    rows = []
    for new in CUTS:
        if new + 42 > 182:
            continue
        gate, future = np.arange(new + 1, new + 22), np.arange(new + 22, new + 43)
        weights = np.random.default_rng(SEED).multinomial(21, np.full(21, 1 / 21), size=DRAWS)
        for gap in (7, 14, 28, 56):
            if new - gap not in CUTS:
                continue
            for seed in SEEDS:
                a, b = load(new, seed), load(new - gap, seed)
                ga, gb, fa, fb = (day_counts(p, d) for p, d in ((a, gate), (b, gate), (a, future), (b, future)))
                boot = (weights @ (ga['top'] - gb['top'])) / (weights @ ga['fraud'])
                point = float((ga['top'].sum() - gb['top'].sum()) / ga['fraud'].sum())
                w = (DAY >= gate[0]) & (DAY <= gate[-1])
                rows.append({'new': new, 'gap': gap, 'seed': seed, 'gate_difference': point,
                             'low': float(np.quantile(boot, .025)), 'high': float(np.quantile(boot, .975)),
                             'always': True, 'team': approve(policy_metrics(Y[w], a[w]), policy_metrics(Y[w], b[w]))[0],
                             'point': point > 0, 'not_worse': float(np.quantile(boot, .025)) > -.01,
                             'better': float(np.quantile(boot, .025)) > 0,
                             'future_new': float(fa['top'].sum() / fa['fraud'].sum()),
                             'future_old': float(fb['top'].sum() / fb['fraud'].sum())})
    summary = {}
    for gate in ('always', 'team', 'point', 'not_worse', 'better'):
        for gap in ('all', 7, 14, 28, 56):
            part = [r for r in rows if gap in ('all', r['gap'])]
            if not part:
                continue
            good = [r for r in part if r['future_new'] > r['future_old']]
            bad = [r for r in part if r['future_new'] <= r['future_old']]
            summary[f'{gate}/{gap}'] = {
                'pairs': len(part), 'good': len(good), 'bad': len(bad), 'accepted': sum(r[gate] for r in part),
                'bad_accepted': sum(r[gate] for r in bad), 'good_blocked': sum(not r[gate] for r in good),
                'future_recall': float(np.mean([r['future_new'] if r[gate] else r['future_old'] for r in part])),
                'best_possible': float(np.mean([max(r['future_new'], r['future_old']) for r in part]))}
            if gap == 'all':
                print(gate, summary[f'{gate}/{gap}'], flush=True)
    return {'pairs': rows, 'summary': summary}


def experiment_e():
    """The same model scored on inputs whose customer keys were built with the other library's rule."""
    window = (DAY >= 162) & (DAY <= 182)
    y = Y[window]
    reference = policy_metrics(y, scores(OUT / 'scores/v1-101-42.npy', 101)[window])
    results = {}
    for kind in ('xgboost', 'lightgbm'):
        for rule, other in (('text', 'missing'), ('missing', 'text')):
            for seed in SEEDS:
                entry = {}
                for name, path in (('same', f'{kind}-{rule}-{seed}'), ('other', f'{kind}-{rule}-served-{other}-{seed}')):
                    p = scores(OUT / f'versions/{path}.npy', 145)[window]
                    m = policy_metrics(y, p)
                    entry[name] = {'ap': m['pr_auc'], 'missed_71': int(((p < .71) & (y == 1)).sum()),
                                   'blocked_normal': int(((p >= .81) & (y == 0)).sum()), 'approved': approve(m, reference)[0],
                                   'failed': [k['name'] for k in approve_checks(m, reference) if not k['passed']]}
                results[f'{kind}/{rule}/{seed}'] = entry
                print(kind, 'trained', rule, 'served', other, seed, entry['same'], entry['other'], flush=True)
    return results


if __name__ == '__main__':
    for name in sys.argv[1:]:
        result = {'b': experiment_b, 'c': experiment_c, 'e': experiment_e, 'f': experiment_f}[name]()
        (OUT / f'gates-{name}.json').write_text(json.dumps(result, indent=1))
