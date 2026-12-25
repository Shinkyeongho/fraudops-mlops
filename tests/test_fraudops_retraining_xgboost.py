import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow/dags'))
from fraudops_pipeline.rules.model_contract import reference_algorithm, validate_model_features
from fraudops_pipeline.requests.admin import run_admin_request
from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.modeling.evaluation import compare_reference, evaluate
from fraudops_pipeline.requests.service import run_service_request
from fraudops_pipeline.modeling.reference import score_registered_reference
from fraudops_pipeline.modeling.team_candidate import fit_team_candidate
from fraudops_pipeline.rules.team_ml import use_ml_source


class FixedCandidate:
    def fit(self, x, y):
        return self

    def predict_proba(self, x):
        risk = np.where(x.C1 > 1, .9, .1)
        return np.column_stack((1 - risk, risk))


class XGBoostCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        use_ml_source(ROOT / 'ml')

    def test_feature_contract_matches_both_algorithms(self):
        builder = SimpleNamespace(feature_names=['amount', 'card'])
        for algorithm, attribute in (('lightgbm', 'feature_name_'), ('xgboost', 'feature_names_in_')):
            model = SimpleNamespace(**{attribute: np.array(['amount', 'card'])})
            contract = validate_model_features(model, builder, algorithm)
            self.assertEqual(contract['feature_count'], 2)
            self.assertEqual(len(contract['ordered_names_sha256']), 64)

    def test_reordered_features_are_rejected(self):
        for algorithm, attribute in (('lightgbm', 'feature_name_'), ('xgboost', 'feature_names_in_')):
            with self.subTest(algorithm=algorithm), self.assertRaisesRegex(ValueError, 'names/order'):
                validate_model_features(SimpleNamespace(**{attribute: ['card', 'amount']}),
                                        SimpleNamespace(feature_names=['amount', 'card']), algorithm)

    def test_missing_or_duplicate_feature_names_are_rejected(self):
        for model, names in ((SimpleNamespace(), ['amount']),
                             (SimpleNamespace(feature_names_in_=['amount', 'amount']), ['amount', 'amount'])):
            with self.assertRaisesRegex(ValueError, 'names/order'):
                validate_model_features(model, SimpleNamespace(feature_names=names), 'xgboost')

    def test_old_reference_identity_and_new_xgboost_identity(self):
        for kind, expected in (('verified_v1_export', 'lightgbm'), ('mlflow_lightgbm', 'lightgbm'),
                               ('mlflow_xgboost', 'xgboost')):
            with self.subTest(kind=kind):
                self.assertEqual(reference_algorithm({'kind': kind, 'model_version': '1'}), expected)

    def test_reference_algorithm_mismatch_and_invalid_version_fail(self):
        for meta in ({'kind': 'mlflow_xgboost', 'model_version': '1', 'algorithm': 'lightgbm'},
                     {'kind': 'mlflow_xgboost', 'model_version': 'champion'},
                     {'kind': 'mlflow_pytorch', 'model_version': '1'}):
            with self.subTest(meta=meta), self.assertRaises(ValueError):
                reference_algorithm(meta)

    def test_reference_export_supports_both_algorithms_and_fixed_uri(self):
        from serving.predictor import FraudPredictor

        for algorithm in ('lightgbm', 'xgboost'):
            for uri in (None, 'runs:/test/model'):
                with self.subTest(algorithm=algorithm, uri=uri), TemporaryDirectory() as directory:
                    root = Path(directory)
                    frame = pd.DataFrame({'TransactionID': [2, 1], 'isFraud': [1, 0], 'C1': [.9, .1],
                                          'day': [3, 3], 'label_status': ['confirmed'] * 2,
                                          'label_available_day': [3, 3]})
                    frame.to_parquet(root / 'validation.parquet', index=False)
                    frame.iloc[::-1].to_parquet(root / 'validation_silver.parquet', index=False)
                    frame.to_parquet(root / 'train.parquet', index=False)
                    (root / 'feature_list.json').write_text('["C1"]')
                    model = SimpleNamespace(meta={'algorithm': algorithm}, self_check=Mock(),
                                            score=lambda records: [r['C1'] for r in records])
                    with patch.object(FraudPredictor, 'load', return_value=model), patch.dict(
                            os.environ, {'MLFLOW_TRACKING_URI': 'sqlite:///' + str(root / 'tracking.db')}):
                        result = score_registered_reference(root, 3, '2', root / 'artifacts', model_uri=uri)
                    model.self_check.assert_called_once()
                    self.assertEqual(result['algorithm'], algorithm)
                    self.assertEqual(result['kind'], 'verified_v1_export' if uri and algorithm == 'lightgbm'
                                     else f'mlflow_{algorithm}')
                    np.testing.assert_allclose(pd.read_csv(root / 'reference_scores.csv').risk_score, [.9, .1])

    def test_team_approval_reads_xgboost_reference(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'candidate'
            bundle.mkdir()
            frame = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'],
                                  'isFraud': [0, 1, 0, 1], 'C1': [1, 2, 1, 2]})
            frame.to_parquet(root / 'train.parquet', index=False)
            frame.to_parquet(root / 'validation.parquet', index=False)
            (root / 'feature_builder.pkl').write_bytes(b'fixture')
            (root / 'feature_list.json').write_text('["C1"]')
            pd.DataFrame({'TransactionID': frame.TransactionID, 'risk_score': [.9, .1, .2, .9]}).to_csv(
                root / 'reference_scores.csv', index=False)
            (root / 'reference.json').write_text(json.dumps({'kind': 'mlflow_xgboost', 'algorithm': 'xgboost',
                'model_version': '2', 'validation_sha256': sha256(root / 'validation.parquet'), 'as_of_day': 3}))
            with patch('fraudops_pipeline.modeling.team_candidate.make_model', return_value=FixedCandidate()):
                result = fit_team_candidate(root, (frame, frame, ['C1'], frame), bundle, 3, 'lightgbm')
            self.assertEqual(result['comparison']['reference_algorithm'], 'xgboost')
            self.assertIn('approved', result['comparison'])
            self.assertIn('71', result['comparison']['reason'])

    def test_educational_comparison_can_read_xgboost_scores(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            frame = pd.DataFrame({'TransactionID': ['1', '2'], 'isFraud': [0, 1]})
            frame.to_csv(root / 'validation.csv', index=False)
            pd.DataFrame({'TransactionID': ['1', '2'], 'risk_score': [.9, .1]}).to_csv(
                root / 'reference_scores.csv', index=False)
            (root / 'reference.json').write_text(json.dumps({'kind': 'mlflow_xgboost', 'algorithm': 'xgboost',
                'model_version': '2', 'threshold': .5, 'as_of_day': 3,
                'validation_sha256': sha256(root / 'validation.csv')}))
            result = compare_reference(root, frame, evaluate(frame.isFraud, [.1, .9], .5), True, 3)
            self.assertEqual(result['reference_algorithm'], 'xgboost')

    def test_admin_rejects_pytorch_before_output_creation(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / 'output'
            with self.assertRaisesRegex(ValueError, 'educational only'):
                run_admin_request(Path(directory), output, {}, 3, run_id='test', candidate_model='pytorch_mlp')
            self.assertFalse(output.exists())

    def test_service_rejects_pytorch_before_db_query(self):
        settings = {'train_start': '2026-12-01T00:00:00Z', 'train_end': '2026-12-03T00:00:00Z',
                    'calibration_end': '2026-12-04T00:00:00Z', 'evaluation_end': '2026-12-05T00:00:00Z',
                    'new_after': '2026-12-01T00:00:00Z', 'label_sources': ['review']}
        payload = {'request_id': 'test', 'selected_transaction_ids': [4],
                   'reason': 'review', 'as_of_time': '2026-12-06T00:00:00Z'}
        loader = Mock()
        with TemporaryDirectory() as directory, self.assertRaisesRegex(ValueError, 'educational only'):
            run_service_request(payload, Path(directory), run_id='test', candidate_model='pytorch_mlp',
                                settings=settings, row_loader=loader)
        loader.assert_not_called()


if __name__ == '__main__':
    unittest.main()
