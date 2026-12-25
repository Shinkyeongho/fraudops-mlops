import json
from datetime import date
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'airflow' / 'dags'))
from fraudops_pipeline.data.snapshot import load_labels, prepare_inputs
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.modeling.pytorch_baseline import predict_candidate
from fraudops_pipeline.modeling.evaluation import evaluate
from fraudops_pipeline.data.mysql_export import write_snapshot


class RetrainingCandidateTest(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.snapshot = self.root / 'snapshot'
        self.snapshot.mkdir()
        self.features = ['TransactionAmt', 'C1']
        (self.snapshot / 'feature_list.json').write_text(json.dumps(self.features), encoding='utf-8')
        self.train = self.frame(1, 40, 20)
        self.train['is_new'] = 1
        self.train.loc[0, ['isFraud', 'label_status', 'label_available_day']] = [0, 'pending', np.nan]
        self.train.loc[1, 'label_available_day'] = 190
        self.train.to_csv(self.snapshot / 'train.csv', index=False)
        self.validation = self.frame(101, 16, 40)
        self.validation.to_csv(self.snapshot / 'validation.csv', index=False)
        # The 16-row fixture holds 8 evaluation frauds; set the gate at that boundary.
        environment = patch.dict('os.environ', {'FRAUDOPS_MIN_EVALUATION_FRAUD': '8'})
        environment.start()
        self.addCleanup(environment.stop)

    def frame(self, first_id, count, day):
        row = np.arange(count)
        return pd.DataFrame({'TransactionID': first_id + row, 'day': day, 'label_available_day': day + 120,
                             'label_status': 'confirmed', 'isFraud': row % 2,
                             'TransactionAmt': 12.0 + row * 0.2, 'C1': row % 5})

    def test_evaluation_fraud_minimum_skips_before_training(self):
        train = self.frame(1, 10_400, 20)
        train['is_new'] = 1
        train.loc[:349, 'isFraud'] = 1
        train.to_csv(self.snapshot / 'train.csv', index=False)
        for fraud_rows, expected in ((7, 'skipped_insufficient_evaluation_labels'), (8, 'ready')):
            with self.subTest(evaluation_fraud=fraud_rows):
                validation = self.frame(50_001, 16, 40)
                validation['isFraud'] = 0
                validation.loc[:fraud_rows - 1, 'isFraud'] = 1
                validation.to_csv(self.snapshot / 'validation.csv', index=False)
                summary, inputs = prepare_inputs(self.snapshot, 183, 10_000, 300)
                self.assertEqual(summary['status'], expected)
                self.assertEqual(summary['counts']['validation_fraud'], fraud_rows)
                self.assertEqual(inputs is None, expected != 'ready')
                if inputs is None:
                    self.assertEqual(summary['missing'], {'evaluation_fraud': 1})

    def test_pending_zero_and_future_confirmed_excluded(self):
        ready = load_labels(self.snapshot / 'train.csv', 183, require_new=True)
        self.assertEqual(len(ready), 38)
        self.assertEqual(set(ready.isFraud), {0, 1})
        self.assertNotIn('1', ready.TransactionID.tolist())
        self.assertNotIn('2', ready.TransactionID.tolist())

    def test_skipped_run_does_not_create_model_files(self):
        output = self.root / 'skipped'
        report = run_candidate(self.snapshot, output, 183)
        self.assertEqual(report['status'], 'skipped_insufficient_labels')
        self.assertEqual(report['counts']['new_confirmed'], 38)
        self.assertEqual([p.name for p in output.iterdir()], ['result.json'])

    def test_snapshot_gate_counts_historical_and_new_fraud_in_training_only(self):
        eligible = self.frame(1, 10_250, 20)
        eligible['isFraud'] = 0
        eligible['is_new'] = 1
        eligible.loc[:249, ['isFraud', 'is_new']] = [1, 0]
        eligible.loc[250:299, 'isFraud'] = 1
        pending = self.frame(30_001, 2, 21).assign(
            isFraud=1, is_new=1, label_status='pending', label_available_day=np.nan)
        future = self.frame(30_003, 2, 22).assign(isFraud=1, is_new=1, label_available_day=200)
        self.frame(20_001, 16, 30).to_csv(self.snapshot / 'calibration.csv', index=False)
        self.frame(21_001, 16, 40).to_csv(self.snapshot / 'validation.csv', index=False)
        for total_fraud, new_confirmed, expected in ((299, 10_000, False), (300, 9_999, False), (300, 10_000, True)):
            with self.subTest(total_fraud=total_fraud, new_confirmed=new_confirmed):
                train = eligible.copy()
                train.loc[0, 'isFraud'] = int(total_fraud == 300)
                train.loc[300, 'is_new'] = int(new_confirmed == 10_000)
                pd.concat([train, pending, future]).to_csv(self.snapshot / 'train.csv', index=False)
                summary, inputs = prepare_inputs(self.snapshot, 183, 10_000, 300)
                self.assertEqual(inputs is not None, expected)
                self.assertEqual(summary['counts']['new_fraud'], 50)
                self.assertEqual(summary['counts']['train_fraud'], total_fraud)
                self.assertEqual(summary['counts']['new_confirmed'], new_confirmed)

    def test_candidate_scores_reload_and_repeat_uses_same_artifact(self):
        import torch

        torch.set_num_threads(2)
        output = self.root / 'trained'
        kwargs = {'min_new_labels': 30, 'min_new_fraud': 10}
        report = run_candidate(self.snapshot, output, 183, **kwargs)
        self.assertEqual(report['status'], 'candidate_ready')
        self.assertTrue(report['metrics']['round_trip_verified'])
        self.assertEqual(sum(report['metrics'][name] for name in ('tn', 'fp', 'fn', 'tp')), len(self.validation))
        self.assertEqual(len(predict_candidate(output, self.validation[self.features])), len(self.validation))
        self.assertEqual(run_candidate(self.snapshot, output, 183, **kwargs), report)
        with self.assertRaisesRegex(ValueError, 'different inputs'):
            run_candidate(self.snapshot, output, 184, **kwargs)

    def test_earlier_validation_window_is_rejected(self):
        self.validation['day'] = 19
        self.validation.to_csv(self.snapshot / 'validation.csv', index=False)
        with self.assertRaisesRegex(ValueError, 'Validation must be later'):
            run_candidate(self.snapshot, self.root / 'invalid', 183, min_new_labels=30, min_new_fraud=10)

    def test_overlap_is_rejected(self):
        self.validation.loc[0, 'TransactionID'] = 3
        self.validation.to_csv(self.snapshot / 'validation.csv', index=False)
        with self.assertRaisesRegex(ValueError, 'same transaction IDs'):
            run_candidate(self.snapshot, self.root / 'invalid', 183, min_new_labels=30, min_new_fraud=10)


    def test_policy_bands_use_exact_raw_boundaries(self):
        bands = evaluate([0, 0, 1, 0, 1, 1], [0.70, 0.71, 0.80, 0.81, 0.81, 0.95], 0.5)['policy_bands']
        self.assertEqual(bands, {'below_71': {'normal': 1, 'fraud': 0},
                                'pass_71_to_below_81': {'normal': 1, 'fraud': 1},
                                'block_81_or_above': {'normal': 1, 'fraud': 2}})

    def test_mysql_snapshot_keeps_only_trusted_labels_and_counts_join_exclusions(self):
        class FeatureBuilder:
            feature_names = ['TransactionAmt', 'C1']

            def transform(self, rows):
                return rows[self.feature_names]

        rows = pd.DataFrame({
            'transaction_id': [1, 2, 3, 4, 5], 'source_dataset': [None] * 5,
            'source_transaction_id': [None] * 5, 'amount': [10] * 5,
            'model_features': ['{"C1":2}'] * 4 + [None],
            'created_at': ['2026-01-02', '2026-01-02', '2026-01-03', '2026-01-04', '2026-01-04'],
            'labeled_at': ['2026-01-04', None, '2026-01-05', '2026-01-05', '2026-01-05'],
            'is_fraud': [0, None, 1, 1, 0],
            'label_source': ['reviewed', None, 'pass_failed', 'reviewed', 'reviewed'],
        })
        target = self.root / 'db-snapshot'
        audit = write_snapshot(rows, FeatureBuilder(), target, origin=date(2026, 1, 1),
                               days=[1, 1, 2, 3, 4], new_after=2, sources={'reviewed'})
        self.assertEqual(audit['unmatched_or_not_available_by_cutoff'], 1)
        self.assertEqual(audit['excluded_untrusted_or_invalid_label'], 1)
        self.assertEqual(audit['excluded_confirmed_without_model_features'], 1)
        self.assertEqual(pd.read_csv(target / 'train.csv').TransactionID.tolist(), [1])
        self.assertEqual(pd.read_csv(target / 'validation.csv').TransactionID.tolist(), [4])


if __name__ == '__main__':
    unittest.main()
