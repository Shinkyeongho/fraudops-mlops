"""The DAG works for any request kind in the registry, and its file stays cheap to parse."""

from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

DAGS = Path(__file__).resolve().parents[1] / 'airflow' / 'dags'
sys.path.insert(0, str(DAGS))
from fraudops_pipeline.requests import kinds
from fraudops_pipeline.requests.run import Run


class RequestKindsTest(unittest.TestCase):
    def test_a_new_kind_needs_only_an_entry_in_the_registry(self):
        replay = kinds.RequestKind(
            validate=Mock(), fetch=Mock(return_value={'phase': 'fetched'}),
            check=Mock(return_value={'should_train': True}), train=Mock(return_value={'status': 'trained'}),
            skip=Mock(return_value={'status': 'skipped'}))
        run = Run('run-1', {'replay_request': {'request_id': 'r-1'}})
        with patch.dict(kinds.REQUEST_KINDS, {'replay_request': replay}):
            self.assertEqual(kinds.fetch(run), {'phase': 'fetched'})
            checked = kinds.check(run)
            self.assertEqual(kinds.train(run, checked), {'status': 'trained'})
            self.assertEqual(kinds.skip(run, checked), {'status': 'skipped'})
        replay.validate.assert_called_once_with(run.conf)
        replay.train.assert_called_once_with(run, checked)

    def test_a_run_carries_one_request_at_most(self):
        with self.assertRaisesRegex(ValueError, '^Choose service_request or admin_request$'):
            kinds.kind_of({'admin_request': {}, 'service_request': {}})
        self.assertIs(kinds.kind_of({'as_of_day': 1}), kinds.SNAPSHOT_RUN)

    def test_dag_files_do_not_load_the_training_libraries(self):
        script = ('import sys, fraudops_retraining, fraudops_drift_monitor; '
                  'print([name for name in ("pandas", "sklearn", "lightgbm", "mlflow", "pymysql")'
                  ' if name in sys.modules])')
        done = subprocess.run([sys.executable, '-c', script], cwd=DAGS, capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.strip().splitlines()[-1], '[]')


if __name__ == '__main__':
    unittest.main()
