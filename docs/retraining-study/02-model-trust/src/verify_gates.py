"""Second check of experiments B-E from the raw CSV and the saved scores, without gates.py or the team's evaluate.py.

Counts must match exactly. Bootstrap figures use another random stream and another method (rows are rebuilt for
every resample), so they are compared within sampling error.
"""
import json
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from paths import OUT, RAW

raw = pd.read_csv(RAW / 'train_transaction.csv', usecols=['TransactionID', 'TransactionDT', 'isFraud'])
raw = raw.sort_values(['TransactionDT', 'TransactionID'], kind='stable').reset_index(drop=True)
raw['day'] = raw.TransactionDT // 86400
stored = np.load(OUT / 'labels.npz')
assert (raw.TransactionID.to_numpy() == stored['transaction_id']).all()
problems, checked = [], 0


def expect(name, got, want, tolerance=1e-12):
    global checked
    checked += 1
    if abs(float(got) - float(want)) > tolerance:
        problems.append((name, float(got), float(want)))


def frame(new, new_end, old, old_end, first, last):
    f = raw[(raw.day >= first) & (raw.day <= last)][['day', 'isFraud']].copy()
    for name, path, end in (('new', new, new_end), ('old', old, old_end)):
        offset = int((raw.day <= end).sum())
        f[name] = np.load(OUT / path)[f.index.to_numpy() - offset].astype(float)  # float32 scores shift sklearn's AP by 1e-9
    return f


def five_conditions(f):
    fraud = f.isFraud == 1
    v = {}
    for side in ('new', 'old'):
        block, auth = f[side] >= .81, f[side] >= .71
        v[side] = dict(ap=average_precision_score(f.isFraud, f[side]), r81=(block & fraud).sum() / fraud.sum(),
                       r71=(auth & fraud).sum() / fraud.sum(), p81=(block & fraud).sum() / max(block.sum(), 1), rate=block.mean(),
                       missed=int((~auth & fraud).sum()), blocked=int((block & ~fraud).sum()))
    n, o = v['new'], v['old']
    ok = [n['ap'] - o['ap'] >= .005, n['r81'] >= o['r81'], n['r71'] >= o['r71'], o['p81'] - n['p81'] <= .02,
          abs(n['rate'] / o['rate'] - 1) <= .30]
    return ok, v


def top_recall(f, side):
    chosen = f.sort_values(side, ascending=False, kind='stable').head(round(1132 / 58731 * len(f)))
    return chosen.isFraud.sum() / f.isFraud.sum()


def resample(f, rng):
    days = f.day.unique()
    return pd.concat([g for d in rng.choice(days, len(days)) for g in (groups[d],)])


V1 = ('scores/v1-101-42.npy', 101)
part = json.loads((OUT / 'gates-b.json').read_text()) if (OUT / 'gates-b.json').exists() else {}
rng = np.random.default_rng(7)
for key, r in part.items():
    kind, rule, seed = key.split('/')
    f = frame(f'versions/{kind}-{rule}-{seed}.npy', 145, *V1, 162, 182)
    ok, v = five_conditions(f)
    expect(f'B {key} ap', v['new']['ap'], r['ap'], 1e-9)
    expect(f'B {key} missed', v['new']['missed'], r['missed_71'])
    expect(f'B {key} blocked', v['new']['blocked'], r['blocked_normal'])
    expect(f'B {key} approved', all(ok), r['approved'])
    if seed == '42':
        groups = dict(list(f.groupby('day')))
        passed = np.array([five_conditions(resample(f, rng))[0] for _ in range(150)])
        want = np.array([r['stability']['pass_all'], *(c['pass'] for c in r['stability']['conditions'].values())])
        got = np.r_[passed.all(axis=1).mean(), passed.mean(axis=0)]
        for name, g, w in zip(('all', *r['stability']['conditions']), got, want):
            expect(f'B {key} share passing {name}', g, w, 4 * np.sqrt(max(w * (1 - w), .005) / 150))

part = json.loads((OUT / 'gates-e.json').read_text()) if (OUT / 'gates-e.json').exists() else {}
for key, r in part.items():
    kind, rule, seed = key.split('/')
    other = 'missing' if rule == 'text' else 'text'
    f = frame(f'versions/{kind}-{rule}-served-{other}-{seed}.npy', 145, *V1, 162, 182)
    ok, v = five_conditions(f)
    expect(f'E {key} ap', v['new']['ap'], r['other']['ap'], 1e-9)
    expect(f'E {key} missed', v['new']['missed'], r['other']['missed_71'])
    expect(f'E {key} blocked', v['new']['blocked'], r['other']['blocked_normal'])
    expect(f'E {key} approved', all(ok), r['other']['approved'])


def pair(name, r, new, c, gap, seed, resamples):
    global groups
    gate = frame(new, c, f'scores/candidate-{c - gap}-{seed}.npy', c - gap, c + 1, c + 21)
    later = frame(new, c, f'scores/candidate-{c - gap}-{seed}.npy', c - gap, c + 22, c + 42)
    expect(f'{name} team', all(five_conditions(gate)[0]), r['team'])
    difference = top_recall(gate, 'new') - top_recall(gate, 'old')
    expect(f'{name} difference', difference, r['gate_difference'])
    expect(f'{name} point', difference > 0, r['point'])
    expect(f'{name} later new', top_recall(later, 'new'), r['future_new'])
    expect(f'{name} later old', top_recall(later, 'old'), r['future_old'])
    if resamples:
        n = round(1132 / 58731 * len(gate))
        for side in ('new', 'old'):
            gate[f'{side}_hit'] = (gate[side].rank(method='first', ascending=False) <= n) & (gate.isFraud == 1)
        by_day = gate.groupby('day')[['new_hit', 'old_hit', 'isFraud']].sum()
        draws = [by_day.loc[rng.choice(by_day.index, 21)].sum() for _ in range(resamples)]
        low = np.quantile([(d.new_hit - d.old_hit) / d.isFraud for d in draws], .025)
        expect(f'{name} low', low, r['low'], .004)


for i, r in enumerate(json.loads((OUT / 'gates-c.json').read_text())['pairs']):
    pair(f"C {r['new']}/{r['gap']}/{r['seed']}", r, f"scores/candidate-{r['new']}-{r['seed']}.npy", r['new'], r['gap'], r['seed'],
         1000 if i % 10 == 0 else 0)
part = json.loads((OUT / 'faults.json').read_text()) if (OUT / 'faults.json').exists() else []
for i, r in enumerate(part):
    path = f"scores/candidate-{r['cutoff']}-{r['seed']}.npy" if r['fault'] == 'healthy' else f"faults/{r['fault']}-{r['cutoff']}-{r['seed']}.npy"
    pair(f"D {r['fault']}/{r['cutoff']}/{r['seed']}", r, path, r['cutoff'], 28, r['seed'], 1000 if i % 6 == 0 else 0)
part = json.loads((OUT / 'gates-f.json').read_text()) if (OUT / 'gates-f.json').exists() else {}


def cut_for(f, point):
    """Lowest score of the new model that still belongs to its first N rows, N = rows the old model sends."""
    n = int((f.old >= point).sum())
    return f.new.nlargest(n).min()


def own_cuts(f, low, high):
    """Move the new model's scores so that its cut-offs fall on 71 and 81 points, then reuse the fixed-point check."""
    moved = f.copy()
    moved['new'] = np.select([f.new >= high, f.new >= low], [.9, .75], .1)
    ok, v = five_conditions(moved)
    ok[0] = average_precision_score(f.isFraud, f.new) - average_precision_score(f.isFraud, f.old) >= .005  # ranking is untouched
    return ok, v


for key, r in part.get('versions', {}).items():
    kind, rule, seed = key.split('/')
    path = f'versions/{kind}-{rule}-{seed}.npy'
    choose, judge = frame(path, 145, *V1, 146, 161), frame(path, 145, *V1, 162, 182)
    low, high = cut_for(choose, .71), cut_for(choose, .81)
    ok, v = own_cuts(judge, low, high)
    expect(f'F {key} cut 71', low, r['cuts'][0])
    expect(f'F {key} cut 81', high, r['cuts'][1])
    expect(f'F {key} approved', all(ok), all(r['checks']))
    expect(f'F {key} missed', v['new']['missed'], r['missed'])
    expect(f'F {key} blocked', v['new']['blocked'], r['blocked_normal'])
    ok, v = own_cuts(judge, cut_for(judge, .71), cut_for(judge, .81))
    expect(f'F {key} same window approved', all(ok), all(r['same_window']['checks']))
    expect(f'F {key} same window missed', v['new']['missed'], r['same_window']['missed'])
    expect(f'F {key} same window blocked', v['new']['blocked'], r['same_window']['blocked_normal'])
for r in part.get('pairs', []) + part.get('faults', []):
    c = r.get('new', r.get('cutoff'))
    fault, gap = r.get('fault', 'healthy'), r.get('gap', 28)
    path = f"scores/candidate-{c}-{r['seed']}.npy" if fault == 'healthy' else f"faults/{fault}-{c}-{r['seed']}.npy"
    f = frame(path, c, f"scores/candidate-{c - gap}-{r['seed']}.npy", c - gap, c + 1, c + 21)
    expect(f"F pair {fault}/{c}/{gap}/{r['seed']}", all(own_cuts(f, cut_for(f, .71), cut_for(f, .81))[0]), r['aligned'])
print('checked', checked, 'differences', len(problems))
for p in problems:
    print(p)
raise SystemExit(bool(problems))
