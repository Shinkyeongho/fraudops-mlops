import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd

sys.path.insert(0,'/opt/airflow/dags')
from fraudops_pipeline.requests.admin import run_admin_request

snapshot=Path('/fixtures/gold-skip')
row=pd.read_csv(snapshot/'train.csv',dtype={'TransactionID':'string'}).iloc[0]
payload={'request_id':'admin-local-smoke-001','transaction_ids':[str(row.TransactionID)],
         'id_namespace':'snapshot_transaction_id'}
os.environ.update(FRAUDOPS_RETRAIN_SNAPSHOT=str(snapshot),FRAUDOPS_RETRAIN_OUTPUT='/results/runs',
                  FRAUDOPS_ML_SOURCE='/team/ml',AIRFLOW__CORE__LOAD_EXAMPLES='false')
subprocess.run(['airflow','db','migrate'],check=True)
subprocess.run(['airflow','dags','test','fraudops_retraining','2026-12-14','--conf',
                json.dumps({'as_of_day':122,'admin_request':payload})],check=True)
path=next(Path('/results/runs/admin-requests').glob('*/status.json'))
first=json.loads(path.read_text())
assert first['state']=='skipped' and first['reason']=='skipped_insufficient_labels'
second=run_admin_request(snapshot,Path('/results/runs'),payload,122,run_id='duplicate-local-check')
assert first['result_path']==second['result_path']
assert len(second['dag_run_ids'])==2
assert not list(Path(first['result_path']).parent.glob('*.joblib'))
print('ADMIN_SMOKE_OK',json.dumps({'state':second['state'],'reason':second['reason'],
      'counts':second['counts'],'included_count':second['selection']['included_count'],
      'dag_run_ids':second['dag_run_ids'],'same_result_on_retry':True}),flush=True)
