"""Exercise the Airflow service DAG with an injected DB outage and recovery."""

from datetime import datetime, timedelta, timezone
from functools import partial
import json
import os
from pathlib import Path
import subprocess
from unittest.mock import Mock, patch

import pandas as pd


subprocess.run(['airflow', 'db', 'migrate'], check=True)
from fraudops_retraining import retraining_dag
from fraudops_pipeline.requests.service import run_service_request

output = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT'])
settings = {
    'train_start': '2026-12-11T00:00:00Z',
    'train_end': '2026-12-13T00:00:00Z',
    'calibration_end': '2026-12-14T00:00:00Z',
    'evaluation_end': '2026-12-15T00:00:00Z',
    'new_after': '2026-12-11T00:00:00Z',
    'label_sources': ['fixture'],
}
conf = {'service_request': {'request_id': 'local-dag-recovery-tx4',
                           'selected_transaction_ids': [4], 'reason': 'local recovery fixture',
                           'as_of_time': '2026-12-17T00:00:00Z'}, 'candidate_model': 'both'}
rows = pd.DataFrame([{'transaction_id': 4, 'created_at': '2026-12-12T00:00:00Z',
                      'is_fraud': None, 'label_source': None, 'labeled_at': None,
                      'model_features': None, 'amount': '10', 'source_dataset': 'fixture',
                      'source_transaction_id': 4}])
fetch = retraining_dag.get_task('fetch_transactions')
configured_delay = fetch.retry_delay.total_seconds()
fetch.retry_delay = timedelta(seconds=0)
base = datetime(2026, 12, 17, tzinfo=timezone.utc)

def run(minute):
    return retraining_dag.test(logical_date=base + timedelta(minutes=minute), run_conf=conf)

def read_status():
    return json.loads(next(output.glob('service-requests/*/status.json')).read_text())

query = Mock(side_effect=RuntimeError('injected DB outage'))
with patch('fraudops_pipeline.requests.service.run_service_request',
           new=partial(run_service_request, settings=settings, row_loader=query)):
    failed = run(0)
    failed_status = read_status()
    assert failed.state == 'failed' and failed_status['state'] == 'failed'
    assert query.call_count == 2
    query.side_effect = None
    query.return_value = rows
    recovered = run(1)
    assert recovered.state == 'success'
    assert recovered.get_task_instance('finalize_result').state == 'success'
    assert recovered.get_task_instance('train_candidate').state == 'skipped'
    final = read_status()
    assert final['evidence_source'] == 'injected_fixture'
    assert final['reason'] == 'skipped_insufficient_labels'
    assert final['selection']['excluded_transactions'] == [{'transaction_id': 4, 'reason': 'label_pending'}]
    assert final['counts']['new_confirmed'] == final['counts']['new_fraud'] == 0
    duplicate = run(2)
    assert duplicate.state == 'success'
    assert query.call_count == 3
    reused = read_status()
    assert len(reused['dag_run_ids']) == 3 and reused['source_sha256'] == final['source_sha256']
    report = {'evidence_source': 'injected_db_failure_and_rows', 'configured_retry_delay_seconds': configured_delay,
              'test_retry_delay_seconds': 0, 'failed_run': failed.run_id, 'retried_queries_before_recovery': 2,
              'recovery_run': recovered.run_id, 'duplicate_run': duplicate.run_id, 'db_calls_total': query.call_count,
              'finalize_result': 'success', 'training_task': 'skipped',
              'reason': final['reason'], 'counts': final['counts'], 'selection': final['selection']}
(output / 'recovery-proof.json').write_text(json.dumps(report, indent=2) + '\n')
