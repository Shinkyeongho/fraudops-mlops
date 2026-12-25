"""Second check of the eight weekly requests. It does not use the DAG's counting code.

The set of trainable transactions of every request is rebuilt from the two source tables. "New" is then the plain set
difference: transactions of this training set that the last completed run did not train on. The original DAG is checked
the same way, which shows how many of the labels it calls new were already trained on.
"""
import json
import sys
import pandas as pd
import pymysql
from paths import HERE

START = pd.Timestamp('2026-01-01')
day = lambda n: START + pd.Timedelta(days=n)
with pymysql.connect(unix_socket='/tmp/deep-mysql.sock', user='root', database='fraudops', init_command="SET time_zone='+00:00'") as c:
    with c.cursor() as cursor:
        cursor.execute('SELECT t.transaction_id, t.created_at, l.labeled_at, l.is_fraud FROM transactions t JOIN fraud_labels l USING (transaction_id)')
        rows = pd.DataFrame(cursor.fetchall(), columns=['id', 'created', 'labeled', 'fraud']).set_index('id')
problems = []


def training_set(as_of, first_as_of=None):
    """Transactions from day 60 to the training end (28-day label delay, 21 evaluation and 16 selection days held back)."""
    end = day((first_as_of or as_of) - 28 - 21 - 16)
    return rows[(rows.created >= day(60)) & (rows.created < end) & (rows.labeled <= day(as_of))]


def stored(name):
    """What each request wrote to its own status file."""
    found = {}
    for path in (HERE / 'run' / name / 'service-requests').glob('*/status.json'):
        status = json.loads(path.read_text())
        found[int(status['request_id'].split('day')[1])] = status
    return dict(sorted(found.items()))


history = stored('repeat-history')
before = set()
print('changed copy')
for as_of, status in history.items():
    batch = training_set(as_of)
    new = batch[~batch.index.isin(before)]
    trains = len(new) >= 10000 and batch.fraud.sum() >= 300
    want = {'new_confirmed': len(new), 'new_fraud': int(new.fraud.sum()), 'train_rows': len(batch), 'train_fraud': int(batch.fraud.sum())}
    if status['counts'] != want or (status['state'] == 'completed') != trains:
        problems.append((as_of, status['state'], status['counts'], want))
    print(as_of, status['state'], want, 'already trained on', len(batch) - len(new))
    if trains:
        before = set(batch.index)
original = stored('repeat-original')
before = set()
print('original DAG')
for as_of, status in original.items():
    batch = training_set(as_of, 155)
    repeated = batch.index.isin(before).sum()
    if status['counts']['new_confirmed'] != len(batch) or status['state'] != 'completed':
        problems.append((as_of, status['state'], status['counts'], len(batch)))
    print(as_of, status['state'], 'called new', status['counts']['new_confirmed'], 'already trained on', repeated)
    before = set(batch.index)
print('requests', len(history), len(original), 'differences', problems)
sys.exit(bool(problems) or len(history) != 8 or len(original) != 8)
