"""Retraining bundles carry the same SHA-256 manifest as the initial training bundle.

Follow-up to the initial-training exception handling (04c5a5f, 1586f00): FraudPredictor.load now
checks manifest.json before unpickling, and ScoreError reaches the retraining retry policy.
"""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.monitoring import alerts as failures
from fraudops_pipeline.modeling.registry import find_or_create_version, write_bundle_manifest
from fraudops_pipeline.rules.team_ml import use_ml_source

BUNDLE_FILES = {'feature_builder.pkl': 'builder', 'feature_list.json': '["C1"]', 'input_schema.json': '{}',
                'meta.json': '{"model_version": "2"}', 'samples.json': '[]'}


def make_bundle(root):
    package = Path(root) / '2'
    package.mkdir()
    for name, text in BUNDLE_FILES.items():
        (package / name).write_text(text, encoding='utf-8')
    return package


def raise_error(error):
    raise error


class BundleManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        use_ml_source(os.environ.get('FRAUDOPS_ML_SOURCE', ROOT / 'ml'))

    def test_manifest_covers_every_bundle_file_and_passes_the_serving_check(self):
        from serving.predictor import MANIFEST, verify_bundle

        with TemporaryDirectory() as root:
            package = make_bundle(root)
            hashes = write_bundle_manifest(package)
            self.assertEqual(sorted(hashes), sorted(BUNDLE_FILES))
            self.assertEqual(json.loads((package / MANIFEST).read_text(encoding='utf-8')), hashes)
            with self.assertNoLogs('serving.predictor', level='WARNING'):
                verify_bundle(package)

    def test_swapped_file_stops_before_loading_and_is_not_retried(self):
        from airflow.exceptions import AirflowFailException
        from serving.predictor import ScoreError, verify_bundle

        with TemporaryDirectory() as root:
            package = make_bundle(root)
            write_bundle_manifest(package)
            (package / 'feature_builder.pkl').write_text('swapped', encoding='utf-8')
            with self.assertRaises(ScoreError) as raised:
                verify_bundle(package)
        self.assertEqual(failures.classify_error(raised.exception), 'input_validation')
        with self.assertRaises(AirflowFailException):
            failures.run_with_retry_policy('register_challenger', raise_error, raised.exception)


class CreateVersionTests(unittest.TestCase):
    def test_version_names_the_logged_model_as_newer_servers_require(self):
        """MLflow 3.18 servers refuse the version without model_id; the local store in the other tests accepts both."""
        for algorithm, flavor in (('lightgbm', 'mlflow.lightgbm'), ('xgboost', 'mlflow.sklearn')):
            client = MagicMock()
            client.search_model_versions.return_value = []
            logged = SimpleNamespace(model_uri='models:/m-1', model_id='m-1')
            with self.subTest(algorithm=algorithm), patch('mlflow.set_experiment'), patch('mlflow.start_run'), \
                 patch('mlflow.log_artifact'), patch(f'{flavor}.log_model', return_value=logged):
                find_or_create_version(client, 'fraud-model', 'run-key', object(), algorithm, Path('candidate'))
                self.assertEqual(client.create_model_version.call_args.kwargs['model_id'], 'm-1')


class ScoringErrorRetryTests(unittest.TestCase):
    """ScoreError is a contract failure; MemoryError and OSError pass through so the task retry applies."""

    @classmethod
    def setUpClass(cls):
        use_ml_source(os.environ.get('FRAUDOPS_ML_SOURCE', ROOT / 'ml'))

    def test_transient_scoring_errors_keep_the_task_retry(self):
        for error, code in ((MemoryError(), 'unexpected'), (OSError('disk busy'), 'connection')):
            with self.subTest(error=type(error).__name__):
                self.assertEqual(failures.classify_error(error), code)
                with self.assertRaises(type(error)):
                    failures.run_with_retry_policy('train_or_reuse', raise_error, error)


if __name__ == '__main__':
    unittest.main()
