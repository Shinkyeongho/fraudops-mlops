"""Second check of the repeated trainings, written without the code that produced them.

Labels come from the raw transaction file, scores from the saved arrays. Recall for the same number of reviews, the 95%
lower bound (other random days, other method) and the five approval conditions are calculated again.
"""
import json
import numpy as np
import pandas as pd
from paths import OUT, RAW

raw = pd.read_csv(RAW / 'train_transaction.csv', usecols=['TransactionID', 'TransactionDT', 'isFraud'])
raw['day'] = raw.TransactionDT // 86400
labels = np.load(f'{OUT}/labels.npz')
saved_day, saved_y = labels['day'], labels['fraud'].astype(int)
raw = raw.sort_values(['TransactionDT', 'TransactionID'], kind='stable').reset_index(drop=True)
shift = int(saved_day[0] - raw.day[0])
print('labels equal to the raw file:', len(raw) == len(saved_y) and bool((raw.isFraud.to_numpy() == saved_y).all()) and bool((raw.day.to_numpy() + shift == saved_day).all()))
days = raw.day + shift


def frame(path, after):
    f = pd.DataFrame({'day': days[days > after].to_numpy(), 'fraud': raw.isFraud[days > after].to_numpy(), 'score': np.load(path).astype(float)})
    return f[f.day.between(162, 182)].reset_index(drop=True)


def ap(f):
    g = f.sort_values('score', ascending=False).groupby('score', sort=False).fraud.agg(['sum', 'size']).cumsum()
    recall = g['sum'] / f.fraud.sum()
    return float((recall.diff().fillna(recall.iloc[0]) * g['sum'] / g['size']).sum())


def facts(f):
    sent, blocked = f[f.score >= .71], f[f.score >= .81]
    return dict(ap=ap(f), missed=int(f.fraud.sum() - sent.fraud.sum()), normal=int((blocked.fraud == 0).sum()), r71=sent.fraud.sum() / f.fraud.sum(),
                r81=blocked.fraud.sum() / f.fraud.sum(), p81=blocked.fraud.mean(), rate=len(blocked) / len(f),
                found=f.nlargest(1132, 'score', keep='first').groupby('day').fraud.sum().reindex(range(162, 183), fill_value=0))


v = frame(f'{OUT}/scores/v1-101-42.npy', 101)
old, total = facts(v), v.groupby('day').fraud.sum()
rng = np.random.default_rng(7)
stored = json.load(open(f'{OUT}/repeat-same-count.json'))
worst = 0
for name, before in stored.items():
    n = facts(frame(f'{OUT}/versions/{name}.npy', 145))
    ok = n['ap'] - old['ap'] >= .005 and n['r81'] >= old['r81'] and n['r71'] >= old['r71'] and n['p81'] >= old['p81'] - .02 and .7 <= n['rate'] / old['rate'] <= 1.3
    gain = (n['found'] - old['found']).to_numpy()
    lows = []
    for _ in range(3000):
        pick = rng.choice(21, 21)
        lows.append(100 * gain[pick].sum() / total.to_numpy()[pick].sum())
    gap, low = 100 * gain.sum() / total.sum(), np.quantile(lows, .025)
    worst = max(worst, abs(low - before['low']))
    same = n['missed'] == before['missed_71'] and abs(gap - before['gap']) < .006 and (low > -1) == before['passes']
    print(f"{name:34s} missed {n['missed']} normal {n['normal']} team {'pass' if ok else 'fail'} | gap {gap:.2f} low {low:.2f} | equal {same}")
print('v1 missed', old['missed'], 'normal', old['normal'], '| largest difference of the lower bound', round(worst, 3))
