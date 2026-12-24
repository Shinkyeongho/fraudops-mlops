"""서정길 2nd request 12-21 (score points adjustable from the admin screen): retraining side.

Checks: the run reads the policy once and keeps it (database, input, default), comparisons count at
the run's points, results record the policy, role names sit beside the earlier names, reuse and
retries keep the first policy, and registration stops when the policy changed after the comparison.
"""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))

from fraudops_pipeline.rules import score_policy as policy_module
from fraudops_pipeline.modeling.evaluation import evaluate
from fraudops_pipeline.rules.score_policy import (default_policy, fix_run_policy, normalize_policy, policy_bands,
                                                  read_database_policy, resolve_policy, same_contract)
from fraudops_pipeline.modeling.team_candidate import compare_policy, fit_team_candidate
from fraudops_pipeline.rules.team_ml import use_ml_source

V1 = normalize_policy({'policy_id': 1, 'signal': 51, 'auth': 71, 'block': 81}, 'database')
V2 = normalize_policy({'policy_id': 2, 'signal': 51, 'auth': 66, 'block': 81}, 'database')


def no_database():
    """Tests must not reach a MySQL server configured on the developer's machine."""
    environment = patch.dict(os.environ)
    environment.start()
    os.environ.pop('FRAUDOPS_DB_HOST', None)
    return environment


class FakeCursor:
    def __init__(self, row, queries):
        self.row, self.queries = row, queries

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query):
        self.queries.append(query)

    def fetchone(self):
        return self.row


class FakeConnection(FakeCursor):
    def cursor(self):
        return FakeCursor(self.row, self.queries)


class ScoresAt68:
    """Candidate scoring 0.68: between 66 and 71, so only the changed policy asks for authentication."""

    def fit(self, features, labels):
        return self

    def predict_proba(self, features):
        risk = np.where(features.C1 > 1, .68, .10)
        return np.column_stack((1 - risk, risk))


class PolicyResolutionTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(no_database().stop)

    def test_default_points_match_team_ml_initial_bands(self):
        use_ml_source(os.environ.get('FRAUDOPS_ML_SOURCE', ROOT / 'ml'))
        from config import POLICY_BANDS

        self.assertEqual(policy_bands(default_policy()), POLICY_BANDS)
        self.assertEqual(default_policy(), {'policy_version': 'default-51-71-81', 'signal': 51, 'auth': 71,
                                            'block': 81, 'source': 'default', 'policy_id': None})

    def test_invalid_points_are_rejected(self):
        for value in ({'signal': 71, 'auth': 71, 'block': 81}, {'signal': 0, 'auth': 71, 'block': 81},
                      {'signal': 51, 'auth': 71, 'block': 101}, {'signal': 51, 'auth': True, 'block': 81},
                      {'signal': 51, 'auth': 71.0, 'block': 81}, {'signal': 51, 'auth': 71},
                      {'signal': 51, 'auth': 71, 'block': 81, 'reason': 'x'}, [51, 71, 81]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_policy(value, 'input')

    def test_database_row_uses_backend_version_format(self):
        queries = []
        policy = read_database_policy(lambda: FakeConnection((2, 51, 66, 81), queries))
        self.assertEqual(policy, V2)
        self.assertEqual(policy['policy_version'], 'v2-51-66-81')
        self.assertEqual(queries, ['SELECT id, `signal`, auth, block FROM score_policies ORDER BY id DESC LIMIT 1'])
        with self.assertRaisesRegex(ValueError, 'no current policy'):
            read_database_policy(lambda: FakeConnection(None, []))

    def test_source_order_database_then_input_then_default(self):
        self.assertEqual(resolve_policy(reader=lambda: V2), V2)
        with self.assertRaisesRegex(ValueError, 'from the database'):
            resolve_policy({'signal': 51, 'auth': 66, 'block': 81}, reader=lambda: V2)
        self.assertEqual(resolve_policy({'signal': 51, 'auth': 66, 'block': 81})['policy_version'], 'input-51-66-81')
        self.assertEqual(resolve_policy()['source'], 'default')
        with patch.dict(os.environ, {'FRAUDOPS_DB_HOST': 'db'}), \
             patch.object(policy_module, 'read_database_policy', return_value=V1):
            self.assertEqual(resolve_policy(), V1)

    def test_policy_fixed_at_start_survives_a_change_during_the_run(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'run-policies' / 'run.json'
            self.assertEqual(fix_run_policy(path, reader=lambda: V1), V1)
            # The administrator saves v2 while the run trains; the run keeps v1, retries included.
            self.assertEqual(fix_run_policy(path, reader=lambda: V2), V1)
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), V1)

    def test_input_policy_must_match_the_fixed_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'run.json'
            fix_run_policy(path, {'signal': 51, 'auth': 66, 'block': 81})
            fix_run_policy(path, {'signal': 51, 'auth': 66, 'block': 81})
            with self.assertRaisesRegex(ValueError, 'already fixed'):
                fix_run_policy(path, {'signal': 51, 'auth': 71, 'block': 81})

    def test_contract_written_before_this_change_is_accepted_once(self):
        old = {'request': {'request_id': 'r'}, 'candidate_model': 'lightgbm'}
        self.assertTrue(same_contract(old, {**old, 'score_policy': V1}))
        self.assertFalse(same_contract({**old, 'score_policy': V1}, {**old, 'score_policy': V2}))


class PolicyComparisonTests(unittest.TestCase):
    labels = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd', 'e'], 'isFraud': [1, 1, 0, 0, 1],
                           'TransactionAmt': ['5', '7', '100', '200', '11']})
    reference = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd', 'e'], 'risk_score': [.65, .66, .70, .81, .50]})
    candidate = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd', 'e'], 'risk_score': [.66, .71, .60, .80, .90]})

    @classmethod
    def setUpClass(cls):
        use_ml_source(os.environ.get('FRAUDOPS_ML_SOURCE', ROOT / 'ml'))

    def test_initial_points_give_the_same_numbers_as_before(self):
        before = compare_policy(self.labels, self.reference, self.candidate)
        after = compare_policy(self.labels, self.reference, self.candidate, V1)
        for side in ('reference', 'candidate'):
            for key in ('fraud_below_71', 'fraud_below_71_amount', 'normal_blocked', 'pass_requests',
                        'confusion_matrices'):
                self.assertEqual(before[side][key], after[side][key])
            self.assertEqual({k: v for k, v in before[side]['metrics'].items() if k != 'policy_version'},
                             {k: v for k, v in after[side]['metrics'].items() if k != 'policy_version'})
        self.assertEqual(after['score_policy'], V1)
        self.assertEqual(after['reference']['metrics']['policy_version'], 'v1-51-71-81')

    def test_auth_66_counts_missed_fraud_and_step_up_at_66(self):
        at_71 = compare_policy(self.labels, self.reference, self.candidate, V1)['reference']
        at_66 = compare_policy(self.labels, self.reference, self.candidate, V2)['reference']
        # Reference frauds score 0.65, 0.66 and 0.50: below 71 all three, below 66 only 0.65 and 0.50.
        self.assertEqual((at_71['fraud_below_auth'], at_71['fraud_below_auth_amount']), (3, '23'))
        self.assertEqual((at_66['fraud_below_auth'], at_66['fraud_below_auth_amount']), (2, '16'))
        self.assertEqual((at_71['pass_requests'], at_66['pass_requests']), (0, 2))
        # At 66 the normal rows scoring 0.70 and 0.81 are both stopped; frauds 0.65 and 0.50 pass.
        self.assertEqual(at_66['confusion_matrices']['at_auth'], {'tn': 0, 'fp': 2, 'fn': 2, 'tp': 1})
        self.assertEqual(at_66['metrics']['policy_points'],
                         {'normal': 0, 'risk_signal': 51, 'step_up_auth': 66, 'block': 81})
        # Earlier names hold the same values until the screen moves to the role names.
        self.assertEqual(at_66['fraud_below_71'], at_66['fraud_below_auth'])
        self.assertEqual(at_66['confusion_matrices']['at_71'], at_66['confusion_matrices']['at_auth'])
        self.assertEqual(at_66['confusion_matrices']['at_81'], at_66['confusion_matrices']['at_block'])

    def test_legacy_evaluation_bands_follow_the_policy(self):
        labels, scores = [0, 0, 1, 0, 1, 1], [0.65, 0.66, 0.70, 0.81, 0.81, 0.95]
        initial = evaluate(labels, scores, 0.5)
        self.assertEqual(initial['policy_bands'], {'below_71': {'normal': 2, 'fraud': 1},
                                                   'pass_71_to_below_81': {'normal': 0, 'fraud': 0},
                                                   'block_81_or_above': {'normal': 1, 'fraud': 2}})
        changed = evaluate(labels, scores, 0.5, V2)
        self.assertEqual(changed['score_bands'], {'below_auth': {'normal': 1, 'fraud': 0},
                                                  'auth_to_below_block': {'normal': 1, 'fraud': 1},
                                                  'block_or_above': {'normal': 1, 'fraud': 2}})
        self.assertEqual(list(changed['policy_bands'].values()), list(changed['score_bands'].values()))
        self.assertEqual(changed['score_policy'], V2)

    def test_team_candidate_records_policy_in_metrics_and_comparison(self):
        from fraudops_pipeline.core.files import sha256

        frame = pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'], 'isFraud': [0, 1, 0, 1], 'C1': [1, 2, 1, 2]})
        with TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = root / 'candidate'
            bundle.mkdir()
            (root / 'feature_builder.pkl').write_bytes(b'fixture')
            (root / 'feature_list.json').write_text('["C1"]', encoding='utf-8')
            (root / 'train.parquet').touch()
            frame.to_parquet(root / 'validation.parquet', index=False)
            pd.DataFrame({'TransactionID': ['a', 'b', 'c', 'd'], 'risk_score': [.2, .3, .2, .3]}).to_csv(
                root / 'reference_scores.csv', index=False)
            (root / 'reference.json').write_text(json.dumps({'kind': 'verified_v1_export', 'model_version': '1',
                'validation_sha256': sha256(root / 'validation.parquet'), 'as_of_day': 302}), encoding='utf-8')
            with patch('fraudops_pipeline.modeling.team_candidate.make_model', return_value=ScoresAt68()):
                report = fit_team_candidate(root, (frame, frame, ['C1'], frame), bundle, 302, 'lightgbm', V2)
        self.assertEqual(report['policy_metrics']['policy_version'], 'v2-51-66-81')
        self.assertEqual(report['policy_metrics']['at_step_up']['recall'], 1.0)  # 0.68 is at or above 66
        self.assertEqual(report['comparison']['score_policy'], V2)
        self.assertIn('66점+', report['comparison']['reason'])


class PolicyRunTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(no_database().stop)
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_service_request_keeps_the_policy_read_at_its_first_phase(self):
        from fraudops_pipeline.requests.service import run_service_request

        settings = {'train_start': '2026-12-01T00:00:00Z', 'train_end': '2026-12-04T00:00:00Z',
                    'calibration_end': '2026-12-05T00:00:00Z', 'evaluation_end': '2026-12-06T00:00:00Z',
                    'new_after': '2026-12-02T12:00:00Z', 'label_sources': ['review']}
        request = {'request_id': 'policy-1', 'selected_transaction_ids': [1], 'reason': 'review',
                   'as_of_time': '2026-12-08T00:00:00Z'}
        rows = pd.DataFrame({'transaction_id': [], 'created_at': [], 'is_fraud': [], 'label_source': [],
                             'labeled_at': [], 'model_features': [], 'amount': [], 'source_dataset': [],
                             'source_transaction_id': []})
        with patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}):
            run_service_request(request, self.root, run_id='run-1', settings=settings, row_loader=lambda *_: rows,
                                phase='fetch', policy_reader=lambda: V1)
            run_service_request(request, self.root, run_id='run-1', settings=settings, phase='assess',
                                policy_reader=lambda: self.fail('the policy must not be read again'))
        contract = json.loads(next((self.root / 'service-requests').glob('*/request.json')).read_text())
        self.assertEqual(contract['score_policy'], V1)

    def test_comparison_made_at_other_points_is_not_reused(self):
        from fraudops_pipeline.modeling.comparison_store import train_or_reuse
        from fraudops_pipeline.core.files import sha256
        from fraudops_pipeline.data.snapshot import snapshot_paths

        snapshot = self.root / 'snapshot'
        snapshot.mkdir()
        for name in ('train.csv', 'validation.csv', 'feature_list.json'):
            (snapshot / name).write_text('fixture')
        counts = {'new_confirmed': 1, 'new_fraud': 1, 'train_rows': 1, 'train_fraud': 1}

        def train(snapshot, output, as_of, *, candidate_model, score_policy):
            paths, _ = snapshot_paths(snapshot)
            result = {'status': 'candidate_ready', 'counts': counts, 'candidate_model': candidate_model,
                      'as_of_day': as_of, 'score_policy': score_policy,
                      'input_sha256': {name: sha256(path) for name, path in paths.items()}}
            output.mkdir()
            (output / 'result.json').write_text(json.dumps(result))
            return result

        with patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}), \
             patch('importlib.metadata.version', return_value='fixture'), \
             patch('fraudops_pipeline.modeling.comparison_store.run_candidate', side_effect=train) as fit:
            first = train_or_reuse(snapshot, self.root, 7, 'lightgbm', '1', counts, V1)
            again = train_or_reuse(snapshot, self.root, 7, 'lightgbm', '1', counts, V1)
            changed = train_or_reuse(snapshot, self.root, 7, 'lightgbm', '1', counts, V2)
        self.assertEqual((first[2], again[3]), (again[2], True))
        self.assertNotEqual(first[2], changed[2])
        self.assertFalse(changed[3])
        self.assertEqual(fit.call_count, 2)

    def test_admin_request_retry_keeps_its_first_policy(self):
        from fraudops_pipeline.requests.admin import run_admin_request

        snapshot = self.root / 'snapshot'
        snapshot.mkdir()
        pd.DataFrame({'TransactionID': ['1'], 'day': [1], 'C1': [1], 'isFraud': [0], 'label_status': ['confirmed'],
                      'label_available_day': [2], 'is_new': [1]}).to_csv(snapshot / 'train.csv', index=False)
        pd.DataFrame({'TransactionID': ['5'], 'day': [3], 'C1': [2], 'isFraud': [1], 'label_status': ['confirmed'],
                      'label_available_day': [4]}).to_csv(snapshot / 'validation.csv', index=False)
        (snapshot / 'feature_list.json').write_text('["C1"]')
        payload = {'request_id': 'admin-policy', 'id_namespace': 'snapshot_transaction_id', 'transaction_ids': ['1']}
        with patch('fraudops_pipeline.requests.admin.run_candidate', side_effect=RuntimeError('stop')):
            with self.assertRaises(RuntimeError):
                run_admin_request(snapshot, self.root / 'out', payload, 4, run_id='run-1', score_policy=V1)
        with patch('fraudops_pipeline.requests.admin.run_candidate', return_value={
                'status': 'skipped_insufficient_labels', 'counts': {}}) as fit:
            run_admin_request(snapshot, self.root / 'out', payload, 4, run_id='run-2', score_policy=V2)
        self.assertEqual(fit.call_args.kwargs['score_policy'], V1)

    def run_dag(self, conf, compared, current, registered=None):
        from fraudops_pipeline.requests import snapshot as snapshot_run
        from fraudops_pipeline.requests.run import Run

        result = {'status': 'candidate_ready', 'counts': {}, 'score_policy': compared,
                  'comparison': {'approved': True, 'status': 'serving_review_required'}}
        registered = registered or {'model_version': '3', 'mlflow_run_id': 'run'}
        with patch.dict(os.environ, {'FRAUDOPS_RETRAIN_OUTPUT': str(self.root / 'out'),
                                     'FRAUDOPS_RETRAIN_SNAPSHOT': str(self.root / 'snapshot'),
                                     'FRAUDOPS_MODEL_ARTIFACTS': str(self.root / 'artifacts')}), \
             patch('fraudops_pipeline.requests.snapshot.run_candidate', side_effect=lambda snapshot, output, *args, **kwargs: (
                 output.mkdir(parents=True), result)[1]) as fit, \
             patch('fraudops_pipeline.requests.snapshot.current_policy', return_value=current), \
             patch('fraudops_pipeline.modeling.registry.register_challenger', return_value=registered) as register:
            (self.root / 'out').mkdir(exist_ok=True)
            response = snapshot_run.train(Run('dag-run', conf), {})
        return response, fit, register

    def test_registration_is_blocked_when_the_policy_changed_after_comparison(self):
        conf = {'as_of_day': 7, 'register_challenger': True, 'score_policy': {'signal': 51, 'auth': 71, 'block': 81}}
        fixed = normalize_policy(conf['score_policy'], 'input')
        changed = normalize_policy({'signal': 51, 'auth': 66, 'block': 81}, 'input')
        response, fit, register = self.run_dag(conf, fixed, changed)
        self.assertEqual(fit.call_args.kwargs['score_policy'], fixed)
        self.assertEqual(response['registration'], {'status': 'blocked_policy_changed',
                                                    'compared_policy_version': 'input-51-71-81',
                                                    'current_policy_version': 'input-51-66-81'})
        register.assert_not_called()
        self.assertFalse((self.root / 'out' / 'registry.json').exists())

    def test_registration_runs_when_the_policy_is_unchanged(self):
        response, _, register = self.run_dag({'as_of_day': 7, 'register_challenger': True},
                                             default_policy(), default_policy())
        register.assert_called_once()
        self.assertEqual(register.call_args.kwargs['policy_now'], default_policy())
        self.assertEqual(response['registration']['status'], 'registered')
        self.assertEqual(response['score_policy'], default_policy())

    def test_registry_refuses_a_result_without_a_current_policy(self):
        from fraudops_pipeline.modeling.registry import PolicyChanged, check_policy_current

        check_policy_current({'score_policy': V1}, V1)
        with self.assertRaisesRegex(PolicyChanged, 'v1-51-71-81 -> v2-51-66-81'):
            check_policy_current({'score_policy': V1}, V2)
        with self.assertRaisesRegex(PolicyChanged, 'no score policy'):
            check_policy_current({}, V1)

    def test_service_requests_cannot_pass_their_own_points(self):
        from fraudops_pipeline.requests.kinds import validate_conf

        with self.assertRaisesRegex(ValueError, 'from the database'):
            validate_conf({'service_request': {}, 'score_policy': {'signal': 51, 'auth': 66, 'block': 81}})
        with self.assertRaises(ValueError):
            validate_conf({'as_of_day': 7, 'score_policy': {'signal': 81, 'auth': 71, 'block': 51}})
        validate_conf({'as_of_day': 7, 'score_policy': {'signal': 51, 'auth': 66, 'block': 81}})


if __name__ == '__main__':
    unittest.main()
