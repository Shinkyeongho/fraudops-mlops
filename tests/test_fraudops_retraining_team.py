import json
import os
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))

from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.data.snapshot import NON_MODEL_COLUMNS, load_features, prepare_inputs
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.data.gold_snapshot import write_team_gold
from fraudops_pipeline.modeling.team_candidate import compare_policy, fit_team_candidate
from fraudops_pipeline.rules.team_ml import use_ml_source


class DeterministicCandidate:
    def fit(self, features, labels):
        return self

    def predict_proba(self, features):
        risk = np.where(features.C1 > 1, .90, .10)
        return np.column_stack((1 - risk, risk))


class TeamRetrainingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        use_ml_source(os.environ.get('FRAUDOPS_ML_SOURCE', ROOT / 'ml'))

    def test_fit_only_uses_mature_training_rows_and_excludes_metadata(self):
        from preprocessing.silver import build

        tx = pd.DataFrame({
            'TransactionID': [1, 2, 3, 4, 5, 6], 'TransactionDT': [86400, 86400, 172800, 172800, 259200, 345600],
            'TransactionAmt': [10.0, 20.0, 30.0, 40.0, 50.0, 60.0], 'ProductCD': ['W', 'W', 'C', 'C', 'S', 'R'],
            'card1': [1] * 6, 'card2': [1] * 6, 'addr1': [1] * 6, 'D1': [0.0] * 6, 'isFraud': [0, 1, 0, 1, 0, 1],
        })
        silver = build(tx, pd.DataFrame({'TransactionID': [1], 'DeviceType': ['desktop']}))
        silver = silver.assign(label_available_day=999, is_new=1, split='train', label_source='reviewed')
        with TemporaryDirectory() as directory:
            snapshot = Path(directory) / 'snapshot'
            audit = write_team_gold(silver, snapshot, days=[1, 2, 3, 4], as_of_day=121, previous_cutoff=121,
                                    maturity_days=120, source_hash='fixture')
            names = load_features(snapshot / 'feature_list.json')
            self.assertFalse(NON_MODEL_COLUMNS.intersection(names))
            self.assertEqual(audit['splits']['train']['eligible'], 2)
            self.assertEqual(audit['splits']['validation']['eligible'], 0)
            with (snapshot / 'feature_builder.pkl').open('rb') as artifact:
                builder = pickle.load(artifact)
            self.assertEqual(builder.feature_names, names)
            self.assertEqual(list(builder.cat_maps['ProductCD']), ['W'])
            rows = pd.read_csv(snapshot / 'train.csv')
            self.assertEqual(rows.TransactionID.tolist(), [1, 2])
            self.assertEqual(list(rows.columns[:len(names)]), names)
            output = Path(directory) / 'run'
            report = run_candidate(snapshot, output, 121)
            self.assertEqual(report['status'], 'skipped_insufficient_labels')
            self.assertEqual(report['counts']['new_confirmed'], 0)
            self.assertEqual([path.name for path in output.iterdir()], ['result.json'])
            with self.assertRaisesRegex(ValueError, 'different label cutoff'):
                prepare_inputs(snapshot, 122, 10000, 300)

    def test_feature_list_rejects_label_and_management_fields(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'feature_list.json'
            for name in ('isFraud', 'split', 'TransactionDT', 'label_available_day'):
                with self.subTest(name=name):
                    path.write_text(json.dumps(['C1', name]), encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, 'metadata'):
                        load_features(path)

    def test_policy_counts_use_team_bands_and_match_scores_by_id(self):
        labels = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'], 'isFraud': [1, 0, 1, 0]})
        reference = pd.DataFrame({'TransactionID': ['d', 'b', 'a', 'c'], 'risk_score': [.50, .81, .70, .71]})
        candidate = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'], 'risk_score': [.71, .80, .81, .51]})
        result = compare_policy(labels, reference, candidate)
        self.assertEqual(result['evaluation_rows'], 4)
        for key, counts in (('reference', (1, 1, 1)), ('candidate', (0, 0, 2))):
            self.assertEqual(tuple(result[key][field] for field in ('fraud_below_71', 'normal_blocked', 'pass_requests')),
                             counts)
        with self.assertRaisesRegex(ValueError, 'exactly the same'):
            compare_policy(labels, reference, candidate.iloc[:-1])
        duplicate = candidate.assign(TransactionID=['a', 'a', 'c', 'd'])
        with self.assertRaises(ValueError):
            compare_policy(labels, reference, duplicate)

    def test_missed_fraud_amount_and_matrices_use_aligned_policy_scores(self):
        labels = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'],
                               'isFraud': [1, 1, 0, 0],
                               'TransactionAmt': ['0.10', '0.20', '100', '200']})
        baseline = pd.DataFrame({'TransactionID': ['d', 'c', 'b', 'a'],
                                 'risk_score': [.81, .70, .71, .70]})
        candidate = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'],
                                  'risk_score': [.71, .81, .81, .70]})
        result = compare_policy(labels, baseline, candidate)
        self.assertEqual(result['reference']['fraud_below_71_amount'], '0.10')
        self.assertEqual(result['candidate']['fraud_below_71_amount'], '0')
        self.assertEqual(result['reference']['confusion_matrices']['at_71'],
                         {'tn': 1, 'fp': 1, 'fn': 1, 'tp': 1})
        self.assertEqual(result['candidate']['confusion_matrices']['at_81'],
                         {'tn': 1, 'fp': 1, 'fn': 1, 'tp': 1})
        no_amount = compare_policy(labels.drop(columns='TransactionAmt'), baseline, candidate)
        self.assertIsNone(no_amount['reference']['fraud_below_71_amount'])
        for invalid in ('NaN', 'Infinity', '-1', 'invalid'):
            with self.subTest(amount=invalid), self.assertRaises(ValueError):
                compare_policy(labels.assign(TransactionAmt=invalid), baseline, candidate)

    def test_gold_candidate_waits_for_v1_and_then_uses_team_approval(self):
        y = [0, 1, 0, 1]
        frame = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'], 'isFraud': y, 'C1': [1, 2, 1, 2]})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'candidate'
            bundle.mkdir()
            (root / 'feature_builder.pkl').write_bytes(b'fixture')
            (root / 'feature_list.json').write_text('["C1"]', encoding='utf-8')
            validation = root / 'validation.parquet'
            (root / 'train.parquet').touch()
            frame.to_parquet(validation, index=False)
            data = (frame, frame, ['C1'], frame)
            with patch('fraudops_pipeline.modeling.team_candidate.make_model', return_value=DeterministicCandidate()):
                first = fit_team_candidate(root, data, bundle, 302, 'lightgbm')
                self.assertEqual(first['comparison']['status'], 'not_evaluated')
                pd.DataFrame({'TransactionID': ['d', 'c', 'b', 'a'], 'risk_score': [.20, .90, .20, .90]}).to_csv(
                    root / 'reference_scores.csv', index=False)
                (root / 'reference.json').write_text(json.dumps({'kind': 'verified_v1_export', 'model_version': '1',
                    'validation_sha256': sha256(validation), 'as_of_day': 302}), encoding='utf-8')
                second = fit_team_candidate(root, data, bundle, 302, 'lightgbm')
            self.assertEqual(second['comparison']['status'], 'serving_review_required')
            self.assertTrue(second['comparison']['approved'])
            self.assertIn('81', second['comparison']['reason'])


if __name__ == '__main__':
    unittest.main()
