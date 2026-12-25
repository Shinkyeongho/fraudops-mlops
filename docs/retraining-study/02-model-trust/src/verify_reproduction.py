"""Counts of the runs with the inputs of the real Airflow environment, computed from the raw CSV without gates.py."""
import json
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from paths import OUT, RAW

raw = pd.read_csv(RAW / 'train_transaction.csv', usecols=['TransactionID', 'TransactionDT', 'isFraud'])
raw = raw.sort_values(['TransactionDT', 'TransactionID'], kind='stable').reset_index(drop=True)
day = raw.TransactionDT // 86400
window = day.between(162, 182).to_numpy()
fraud = raw.isFraud.to_numpy()[window] == 1


def look(name, end):
    s = np.load(f'{OUT}/{name}.npy')[window[(day > end).to_numpy()]].astype(float)
    block, auth = s >= .81, s >= .71
    top = np.argsort(-s, kind='stable')[:1132]
    return {'ap': average_precision_score(fraud, s), 'missed_71': int((fraud & ~auth).sum()), 'blocked_normal': int((block & ~fraud).sum()),
            'sent_71': int(auth.sum()), 'recall_top': fraud[top].sum() / fraud.sum(), 'r81': (block & fraud).sum() / fraud.sum(),
            'r71': (auth & fraud).sum() / fraud.sum(), 'p81': (block & fraud).sum() / block.sum(), 'rate': block.mean()}


v1 = look('scores/v1-101-42', 101)
result = {}
for name in ('text-lightgbm', 'pandas2-lightgbm', 'pandas2-xgboost'):
    n = look(f'versions/airflow-{name}-42', 145)
    n['checks'] = [bool(x) for x in (n['ap'] - v1['ap'] >= .005, n['r81'] >= v1['r81'], n['r71'] >= v1['r71'], v1['p81'] - n['p81'] <= .02,
                                     abs(n['rate'] / v1['rate'] - 1) <= .3)]
    n['approved'] = all(n['checks'])
    result[name] = {k: float(v) if isinstance(v, np.floating) else v for k, v in n.items()}
    print(name, result[name]['missed_71'], n['blocked_normal'], n['sent_71'], round(100 * n['recall_top'], 1), round(100 * (n['r81'] - v1['r81']), 2), n['approved'])
json.dump(result, open(f'{OUT}/reproduction.json', 'w'), indent=1)
