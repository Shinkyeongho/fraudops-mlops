import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from filelock import FileLock, Timeout
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'airflow' / 'dags'))
from fraudops_pipeline.requests.admin import normalize_request, run_admin_request, selected_transactions


class AdminRequestTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.snapshot = self.root / 'snapshot'
        self.snapshot.mkdir()
        pd.DataFrame({'TransactionID': ['1','2','3','4'], 'day':[1,1,1,1], 'C1':[1,2,3,4],
                      'isFraud':[0,1,None,1], 'label_status':['confirmed','confirmed','pending','confirmed'],
                      'label_available_day':[2,2,None,7], 'is_new':[1,1,0,1]}).to_csv(
                          self.snapshot / 'train.csv', index=False)
        pd.DataFrame({'TransactionID':['5'], 'day':[3], 'C1':[2], 'isFraud':[1],
                      'label_status':['confirmed'], 'label_available_day':[4]}).to_csv(
                          self.snapshot / 'validation.csv', index=False)
        (self.snapshot / 'feature_list.json').write_text('["C1"]')
        self.payload = {'request_id':'admin-001', 'id_namespace':'snapshot_transaction_id',
                        'transaction_ids':['1','2','2','3','4','5','99']}

    def run_request(self, payload=None, run_id='run-1'):
        return run_admin_request(self.snapshot, self.root/'out', payload or self.payload, 4, run_id=run_id)

    def test_selection_excludes_pending_future_heldout_and_missing(self):
        result = selected_transactions(self.snapshot, normalize_request(self.payload), 4)
        self.assertEqual(result['included_ids'], ['1','2'])
        self.assertEqual(result['selected_count'], 6)
        self.assertEqual({r['reason'] for r in result['excluded']},
                         {'label_pending','label_after_cutoff','held_out_transaction',
                          'not_in_prepared_training_snapshot'})

    def test_request_validation(self):
        for ids in ([], [True], [{}], ['']):
            with self.assertRaises(ValueError):
                normalize_request({**self.payload,'transaction_ids':ids})
        with self.assertRaises(ValueError):
            normalize_request({**self.payload,'id_namespace':'service_transaction_id'})

    def test_selected_rows_do_not_bypass_existing_minimums(self):
        status = self.run_request()
        self.assertEqual(status['state'], 'skipped')
        self.assertEqual(status['reason'], 'skipped_insufficient_labels')
        self.assertEqual(status['counts']['new_confirmed'], 2)
        self.assertEqual(status['counts']['new_fraud'], 1)
        self.assertEqual(list(Path(status['result_path']).parent.iterdir()), [Path(status['result_path'])])

    def test_duplicate_request_reuses_execution_and_conflicts_are_rejected(self):
        first = self.run_request()
        with patch('fraudops_pipeline.requests.admin.run_candidate') as fit:
            second = self.run_request(run_id='run-2')
        fit.assert_not_called()
        self.assertEqual(second['result_path'], first['result_path'])
        self.assertEqual(second['dag_run_ids'], ['run-1','run-2'])
        with self.assertRaisesRegex(ValueError, 'different inputs'):
            self.run_request({**self.payload,'transaction_ids':['1']})

    def test_no_eligible_selection_does_not_train(self):
        with patch('fraudops_pipeline.requests.admin.run_candidate') as fit:
            status = self.run_request({**self.payload,'transaction_ids':['5','99']})
        fit.assert_not_called()
        self.assertEqual(status['reason'],'no_eligible_selected_transactions')

    def test_failure_is_recorded_and_retry_can_finish(self):
        with patch('fraudops_pipeline.requests.admin.run_candidate',side_effect=RuntimeError('fixture failure')):
            with self.assertRaises(RuntimeError):
                self.run_request()
        status_path = next((self.root/'out').glob('admin-requests/*/status.json'))
        self.assertEqual(json.loads(status_path.read_text())['state'],'failed')
        retry = self.run_request(run_id='retry')
        self.assertEqual(retry['state'],'skipped')
        self.assertEqual(retry['dag_run_ids'],['run-1','retry'])

    def test_concurrent_request_cannot_train_under_same_lock(self):
        status = self.run_request()
        with FileLock(str(Path(status['status_path']).parent/'request.lock')):
            with self.assertRaises(Timeout):
                self.run_request(run_id='overlap')

    def test_input_change_under_same_request_is_rejected(self):
        self.run_request()
        with (self.snapshot/'feature_list.json').open('a') as stream:
            stream.write('\n')
        with self.assertRaisesRegex(ValueError,'different inputs'):
            self.run_request()

    def test_candidate_comparison_is_preserved_without_overriding_approval(self):
        result = {'status':'candidate_ready', 'counts':{'new_confirmed':10000,'new_fraud':300},
                  'comparison':{'status':'rejected_metrics','approved':False}}
        with patch('fraudops_pipeline.requests.admin.run_candidate',return_value=result) as fit:
            status = self.run_request()
        self.assertEqual(status['state'],'completed')
        self.assertFalse(status['comparison']['approved'])
        self.assertEqual(fit.call_args.args[0],self.snapshot)
        self.assertEqual(status['selection']['included_count'],2)


if __name__ == '__main__':
    unittest.main()
