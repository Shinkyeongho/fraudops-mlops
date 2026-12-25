"""From confirmed labels in the service database to a registered challenger, in one test.

The other tests check single steps with stand-ins. Here the steps of the retraining DAG run after each
other with small real models and a temporary SQLite registry; only the MySQL server is replaced. The data
is synthetic and says nothing about model quality.
"""

import json
import os
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'airflow' / 'dags'), str(ROOT / 'ml'), str(ROOT / 'tests' / 'golden')]

from scenarios import (ALL_SCORE_POINTS, DB_SETTINGS, FEATURES, FakeDatabase, environment,  # noqa: E402
                       service_conf, service_rows)

MODEL = 'fraud-model'


def small_candidate(kind, pos_weight, seed=42):
    from lightgbm import LGBMClassifier
    from xgboost import XGBClassifier

    if kind == 'lightgbm':
        return LGBMClassifier(n_estimators=20, min_child_samples=5, verbosity=-1, n_jobs=1, random_state=seed)
    return XGBClassifier(n_estimators=20, max_depth=3, n_jobs=1, tree_method='hist', random_state=seed)


class ServiceToRegistryTests(unittest.TestCase):
    def setUp(self):
        import config
        import mlflow
        import pymysql

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.database = FakeDatabase(service_rows())
        previous_uri = mlflow.get_tracking_uri()
        self.addCleanup(mlflow.set_tracking_uri, previous_uri)
        tracking = f'sqlite:///{self.root / "tracking.db"}'
        self.use(patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}))
        self.use(environment(self.root, **DB_SETTINGS, MLFLOW_TRACKING_URI=tracking, FRAUDOPS_CODE_VERSION='abc123',
                             FRAUDOPS_REFERENCE_VERSION='champion'))
        os.environ.pop('FRAUDOPS_REFERENCE_MODEL_URI')  # the serving model comes from the registry
        self.use(patch.object(pymysql, 'connect', self.database.connect))
        self.use(patch.object(config, 'RETRAIN_MIN_NEW_LABELS', 200))
        self.use(patch.object(config, 'RETRAIN_MIN_NEW_FRAUD', 40))
        self.use(patch('training.candidates.make_candidate', small_candidate))
        mlflow.set_tracking_uri(tracking)
        self.client = mlflow.MlflowClient()
        for name in ('first-training', 'fraudops-retraining'):
            mlflow.create_experiment(name, artifact_location=(self.root / 'mlruns').as_uri())
        self.serve_first_model()

    def use(self, context):
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def serve_first_model(self):
        """Version 1 learned every label one row too late: it blocks as many transactions as a proper model, but
        the wrong ones. A candidate must beat it without changing the block rate by more than 30%."""
        import mlflow
        from preprocessing.features import FeatureBuilder
        from serving.predictor import to_frame

        labeled = [row for row in service_rows(300) if row[4] and row[6] is not None]
        silver = to_frame([json.loads(row[4]) for row in labeled], FEATURES).assign(day=100)
        builder = FeatureBuilder().fit(silver)
        labels = [row[6] for row in labeled]
        model = small_candidate('lightgbm', 1).fit(builder.transform(silver), labels[-1:] + labels[:-1])
        mlflow.set_experiment('first-training')
        with mlflow.start_run():
            mlflow.lightgbm.log_model(model, name='model', registered_model_name=MODEL)
        self.client.set_registered_model_alias(MODEL, 'champion', '1')
        bundle = self.root / 'models' / '1'
        bundle.mkdir(parents=True)
        (bundle / 'feature_builder.pkl').write_bytes(pickle.dumps(builder))
        sample = json.loads(silver.head(1).to_json(orient='records'))[0]
        for name, content in {
                'input_schema.json': {**FEATURES, 'day': 'int64'}, 'feature_list.json': builder.feature_names,
                'meta.json': {'model_name': MODEL, 'algorithm': 'lightgbm', 'model_version': '1'},
                'samples.json': [{'input': sample, 'expected_score':
                                  float(model.predict_proba(builder.transform(silver.head(1)))[0, 1])}]}.items():
            (bundle / name).write_text(json.dumps(content), encoding='utf-8')

    def retrain(self):
        """The calls of the DAG tasks fetch_transactions, check_data and train_candidate."""
        from fraudops_pipeline.requests import kinds
        from fraudops_pipeline.requests.run import Run

        run = Run('run-1', service_conf('service-1', candidate_model='both'))
        kinds.fetch(run)
        checked = kinds.check(run)
        self.assertTrue(checked['should_train'], checked)
        return kinds.train(run, checked)

    def register(self, status):
        """What an administrator runs after the review: cli.py register-challenger."""
        from fraudops_pipeline.modeling.registry import register_challenger

        return register_challenger(Path(status['status_path']).parent / 'snapshot',
                                   Path(status['result_path']).parent / status['comparison']['selected'],
                                   self.root / 'models')

    def versions(self):
        return sorted(int(item.version) for item in self.client.search_model_versions(f"name = '{MODEL}'"))

    def alias(self, name):
        return str(self.client.get_model_version_by_alias(MODEL, name).version)

    def test_confirmed_labels_become_a_challenger(self):
        from serving.predictor import FraudPredictor

        status = self.retrain()
        comparison = status['comparison']
        self.assertEqual((status['state'], comparison['approved']), ('completed', True))
        self.assertEqual(comparison['reference_version'], '1')  # champion, looked up in the registry
        self.assertEqual(self.versions(), [1])  # a comparison alone registers nothing

        for candidate in comparison['candidates'].values():  # every group column adds up to the whole evaluation
            for segment in ('amount', 'address', 'identity'):
                rows = [item['rows'] for item in candidate['segments'] if item['segment'] == segment]
                self.assertEqual(sum(rows), comparison['evaluation_rows'] if rows else 0)

        registered = self.register(status)
        self.assertEqual(self.register(status)['model_version'], registered['model_version'])
        self.assertEqual((self.versions(), self.alias('challenger'), self.alias('champion')), ([1, 2], '2', '1'))
        served = FraudPredictor.load('2', artifacts_root=str(self.root / 'models'))
        self.assertEqual(served.self_check()['n_samples'], 5)

        # The result, the serving files and the MLflow run name the same code, libraries and data.
        result = json.loads((Path(status['result_path'])).read_text(encoding='utf-8'))
        tags = self.client.get_run(registered['mlflow_run_id']).data.tags
        self.assertEqual(served.meta['versions'], result['versions'])
        self.assertEqual(tags['fraudops.code_commit'], 'abc123')
        self.assertEqual(tags['fraudops.code_sha256'], result['versions']['code_sha256'])
        self.assertEqual(json.loads(tags['fraudops.data_sha256']), result['input_sha256'])

    def test_a_policy_change_after_the_comparison_stops_the_registration(self):
        from fraudops_pipeline.modeling.registry import PolicyChanged

        status = self.retrain()
        signal, auth, block = ALL_SCORE_POINTS
        self.database.policies = [(2, signal, auth - 5, block)]
        with self.assertRaises(PolicyChanged):
            self.register(status)
        self.assertEqual(self.versions(), [1])


if __name__ == '__main__':
    unittest.main()
