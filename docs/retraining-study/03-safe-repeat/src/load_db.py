"""Fill the throwaway database with real IEEE-CIS transactions, one third of them, days 60-182.

created_at follows the original transaction time; a label arrives 28 days later. Only the columns the model
inputs need most are stored, because this test is about run control, not model quality.
"""
import json
import sys
from pathlib import Path
from paths import HERE
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / '01-retraining-timing/src'))
from common import *
import pandas as pd
import pymysql

COLUMNS = ['TransactionID', 'TransactionDT', 'TransactionAmt', 'ProductCD', 'P_emaildomain', 'dist1', 'isFraud',
           *[f'card{i}' for i in range(1, 7)], 'addr1', 'addr2', *[f'C{i}' for i in range(1, 15)],
           'D1', 'D2', 'D4', 'D10', 'D15', *[f'M{i}' for i in range(1, 10)]]
ORIGIN = pd.Timestamp('2026-01-01', tz='UTC')
raw = pd.read_csv(RAW / 'train_transaction.csv', usecols=COLUMNS)
day = raw.TransactionDT // 86400
keep = day.between(60, 182) & (raw.TransactionID % 3 == 0)
raw = raw[keep].reset_index(drop=True)
created = ORIGIN + pd.to_timedelta(raw.TransactionDT, unit='s')
labeled = created + pd.Timedelta(days=28)
features = raw.drop(columns=['TransactionID', 'isFraud']).astype(object)
records = [json.dumps({k: v for k, v in row.items() if v == v and v is not None}, default=float)
           for row in features.to_dict('records')]
sql_time = lambda s: s.dt.strftime('%Y-%m-%d %H:%M:%S').tolist()
created, labeled = sql_time(created), sql_time(labeled)
connection = pymysql.connect(unix_socket='/tmp/deep-mysql.sock', user='root', database='fraudops', autocommit=False,
                             init_command="SET time_zone='+00:00'")
with connection, connection.cursor() as cursor:
    cursor.execute('SELECT COUNT(*) FROM transactions')
    if cursor.fetchone()[0]:
        raise SystemExit('transactions already loaded')
    ids = raw.TransactionID.tolist()
    amounts, labels = raw.TransactionAmt.tolist(), raw.isFraud.tolist()
    for a in range(0, len(raw), 5000):
        part = range(a, min(a + 5000, len(raw)))
        cursor.executemany('INSERT INTO transactions (transaction_id, idempotency_key, source_dataset, source_transaction_id, '
                           'amount, model_features, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)',
                           [(ids[i], f'ieee-{ids[i]}', 'train', ids[i], amounts[i], records[i], created[i]) for i in part])
        cursor.executemany('INSERT INTO fraud_labels VALUES (%s,%s,%s,%s)',
                           [(ids[i], labels[i], 'ieee-cis-replay', labeled[i]) for i in part])
    connection.commit()
(HERE / 'run/selected.json').write_text(json.dumps(ids[0]))  # the transaction every test request names
print('rows', len(raw), 'fraud', int(raw.isFraud.sum()), 'per day', round(len(raw) / 123))
