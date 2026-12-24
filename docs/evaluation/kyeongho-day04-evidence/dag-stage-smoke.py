"""Exercise the production DAG graph with an explicit test-only DB loader."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import numpy as np
import pandas as pd

root = Path('/results')
os.environ.update(
    PYTHONPATH='/repo/airflow/dags:/repo/tests', FRAUDOPS_ML_SOURCE='/repo/ml',
    FRAUDOPS_RETRAIN_OUTPUT='/results/runs', FRAUDOPS_RETRAIN_SNAPSHOT='/fixtures/gold-skip',
    AIRFLOW__CORE__LOAD_EXAMPLES='false',
    FRAUDOPS_TRAIN_START='2026-12-01T00:00:00Z', FRAUDOPS_TRAIN_END='2026-12-04T00:00:00Z',
    FRAUDOPS_CALIBRATION_END='2026-12-05T00:00:00Z', FRAUDOPS_EVALUATION_END='2026-12-06T00:00:00Z',
    FRAUDOPS_NEW_LABELS_AFTER='2026-12-02T12:00:00Z', FRAUDOPS_LABEL_SOURCES='["review"]',
)
header = '''# Test harness only: inject synthetic service rows into the unchanged DAG graph.
from fraudops_pipeline.requests import service as _service
from test_fraudops_retraining_service import fixture as _fixture
_original_service_request = _service.run_service_request
def _fixture_service_request(*args, **kwargs):
    kwargs['row_loader'] = lambda *_: _fixture()
    return _original_service_request(*args, **kwargs)
_service.run_service_request = _fixture_service_request
'''
dag_dir = Path('/opt/airflow/dags')
dag_dir.mkdir(parents=True, exist_ok=True)
(dag_dir/'fraudops_retraining.py').write_text(header + Path('/repo/airflow/dags/fraudops_retraining.py').read_text(encoding='utf-8-sig'))
subprocess.run(['airflow','db','migrate'], check=True)
request={'request_id':'day04-pending-4','selected_transaction_ids':[4],
         'reason':'synthetic DAG verification','as_of_time':'2026-12-08T00:00:00Z'}
ready = root/'synthetic-ready'
ready.mkdir(exist_ok=True)
for split, n, day, start in [('train',10000,1,1),('calibration',100,2,20001),('validation',100,3,30001)]:
    rows=np.arange(n)
    labels=(rows % 100 < 3).astype(int)
    pd.DataFrame({'TransactionID':start+rows,'day':day,'label_available_day':day+1,
                  'label_status':'confirmed','isFraud':labels,'is_new':1,
                  'C1':labels*4+rows%3,'TransactionAmt':10+rows%5}).to_csv(ready/f'{split}.csv',index=False)
(ready/'feature_list.json').write_text('["C1","TransactionAmt"]')
cases=[('service', '2026-12-13', {'service_request':request}),
       ('snapshot','2026-12-14', {'as_of_day':122}),
       ('sufficient_training','2026-12-15',{'as_of_day':10})]
results={}
for name, logical_date, conf in cases:
    if name=='sufficient_training':
        os.environ['FRAUDOPS_RETRAIN_SNAPSHOT']=str(ready)
    subprocess.run(['airflow','dags','test','fraudops_retraining',logical_date,'--conf',json.dumps(conf)],check=True)
    with sqlite3.connect('/opt/airflow/airflow.db') as connection:
        run=connection.execute('SELECT run_id,state FROM dag_run WHERE dag_id=? ORDER BY id DESC LIMIT 1',
                               ('fraudops_retraining',)).fetchone()
        states=dict(connection.execute('SELECT task_id,state FROM task_instance WHERE dag_id=? AND run_id=?',
                                       ('fraudops_retraining',run[0])).fetchall())
    trained=name=='sufficient_training'
    assert states['train_candidate']==('success' if trained else 'skipped'), states
    assert states['skip_training']==('skipped' if trained else 'success'), states
    assert all(states[k]=='success' for k in ['fetch_transactions','check_data','choose_training_path','finalize_result']),states
    assert run[1]=='success',run
    results[name]={'dag_run_id':run[0],'dag_state':run[1],'task_states':states}
key=hashlib.sha256(request['request_id'].encode()).hexdigest()[:24]
status=json.loads((root/'runs'/'service-requests'/key/'status.json').read_text())
assert status['evidence_source']=='injected_fixture'
assert status['selection']['excluded_transactions']==[{'transaction_id':4,'reason':'label_pending'}]
results['service'].update(counts=status['counts'],missing=status['missing'],
                          excluded=status['selection']['excluded_transactions'],evidence_source=status['evidence_source'])
assert not list((root/'runs'/'service-requests').rglob('*.joblib'))
assert list((root/'runs').rglob('weights.pt'))
results['service_model_files_created']=0
results['sufficient_training']['scope']='Synthetic legacy PyTorch snapshot; model training verified, production model comparison not evaluated'
results['scope']='Local Airflow dags test; service DB rows injected as synthetic fixture'
(root/'dag-branch-summary.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
print('DAG_BRANCH_SMOKE_OK',json.dumps(results),flush=True)
