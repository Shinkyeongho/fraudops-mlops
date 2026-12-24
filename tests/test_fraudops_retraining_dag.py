import unittest

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'airflow' / 'dags'))
from fraudops_pipeline.requests import snapshot as snapshot_run
from fraudops_pipeline.requests.kinds import validate_conf
from fraudops_pipeline.requests.run import Run
from fraudops_retraining import retraining_dag


class RetrainingDagTests(unittest.TestCase):
    def test_training_and_skip_paths_join_after_validation(self):
        self.assertEqual(retraining_dag.get_task('fetch_transactions').downstream_task_ids, {'check_data'})
        self.assertEqual(retraining_dag.get_task('choose_training_path').downstream_task_ids,
                         {'train_candidate', 'skip_training'})
        self.assertEqual(retraining_dag.get_task('finalize_result').upstream_task_ids,
                         {'train_candidate', 'skip_training'})
        self.assertEqual(retraining_dag.get_task('finalize_result').trigger_rule.value,
                         'none_failed_min_one_success')

    def test_ambiguous_request_and_invalid_registration_are_rejected_before_query(self):
        for conf in ({'service_request': {}, 'admin_request': {}},
                     {'service_request': {}, 'register_challenger': 'false'},
                     {'service_request': {}, 'register_challenger': True},
                     {'as_of_day': True}):
            with self.assertRaises(ValueError):
                validate_conf(conf)

    def test_legacy_skip_check_preserves_existing_threshold_gate(self):
        with patch.dict('os.environ', {'FRAUDOPS_RETRAIN_SNAPSHOT': '/prepared'}):
            with patch('fraudops_pipeline.requests.snapshot.prepare_inputs', return_value=(
                {'status': 'skipped_insufficient_labels', 'counts': {'new_confirmed': 1}, 'input_sha256': {}}, None)):
                result = snapshot_run.check(Run('skip-check', {'as_of_day': 122}))
        self.assertFalse(result['should_train'])
        self.assertEqual(result['counts']['new_confirmed'], 1)

    def test_snapshot_change_cannot_start_training_after_validation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('train.csv', 'validation.csv', 'feature_list.json'):
                (root / name).write_text('changed input')
            with patch.dict('os.environ', {'FRAUDOPS_RETRAIN_SNAPSHOT': str(root),
                                          'FRAUDOPS_RETRAIN_OUTPUT': str(root / 'output')}):
                with patch('fraudops_pipeline.requests.snapshot.run_candidate') as fit:
                    with self.assertRaisesRegex(ValueError, 'changed between'):
                        snapshot_run.train(Run('mutation', {'as_of_day': 122}), {'input_sha256': {}})
                fit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
