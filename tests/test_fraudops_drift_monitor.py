"""Operational drift monitor (instructor feedback round 1, item 5): report contract and calculations."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
sys.path.insert(0, str(ROOT))

from fraudops_pipeline.monitoring.drift_report import (COLUMNS, band_edges, band_rates, build_report,
                                                       default_windows, distribution_entry, no_change_psi, psi,
                                                       read_windows)
from fraudops_pipeline.rules.score_policy import default_policy, normalize_policy

UTC = timezone.utc
NOW = datetime(2026, 12, 21, 8, 30, tzinfo=UTC)
WINDOWS = {'baseline_start': '2026-12-11T00:00:00Z', 'baseline_end': '2026-12-18T00:00:00Z',
           'current_start': '2026-12-18T00:00:00Z', 'current_end': '2026-12-25T00:00:00Z'}


def fixture_rows(label_source=None, fraud_every=4):
    """Shaped like the team test DB: 16 v1 + 2 v2 scores on 12-11..12-17, 100 v1 scores on 12-21."""
    rows, prediction = [], 0
    rng = np.random.default_rng(7)
    for i in range(18):
        prediction += 1
        rows.append([i + 1, Decimal(str(round(20 + 10 * i, 2))), datetime(2026, 12, 11 + i % 7, 8, 0),
                     prediction, Decimal(str(round(0.02 + 0.01 * i, 9))), '1' if i < 16 else '2', None, None, None])
    for i in range(100):
        prediction += 1
        fraud = i % fraud_every == 0
        labeled = label_source is not None
        rows.append([100 + i, Decimal(str(round(float(rng.lognormal(4.5, 1)), 2))), datetime(2026, 12, 21, 3, 11),
                     prediction, Decimal(str(round(float(rng.beta(1, 8 if not fraud else 1.5)), 9))), '1',
                     int(fraud) if labeled else None, label_source, datetime(2026, 12, 21, 4, 0) if labeled else None])
    # Repeated prediction for one transaction, an unscored prediction and a non-numeric model label.
    rows.append([100, Decimal('5000'), datetime(2026, 12, 21, 3, 11), prediction + 1, Decimal('0.99'), '1',
                 None, None, None])
    rows.append([500, Decimal('10'), datetime(2026, 12, 21, 3, 12), prediction + 2, None, '1', None, None, None])
    rows.append([501, Decimal('10'), datetime(2026, 12, 21, 3, 13), prediction + 3, Decimal('0.5'), 'demo',
                 None, None, None])
    return pd.DataFrame(rows, columns=COLUMNS)


def large_rows(shift, rows=1200):
    """Enough v1 rows in both windows for a judgment; the current window moved by shift standard deviations."""
    rng = np.random.default_rng(11)
    frame = []
    for i in range(2 * rows):
        current = i >= rows
        created = datetime(2026, 12, 20 if current else 12, 1, 0) + timedelta(seconds=i)
        amount = float(np.exp(4.5 + rng.standard_normal() + (shift if current else 0)))
        score = float(1 / (1 + np.exp(-(-3 + rng.standard_normal() + (shift if current else 0)))))
        frame.append([i + 1, Decimal(f'{amount:.2f}'), created, i + 1, Decimal(f'{score:.9f}'), '1', None, None, None])
    return pd.DataFrame(frame, columns=COLUMNS)


def report(rows=None, **options):
    options = {'policy': default_policy(), 'as_of': NOW, 'run_purpose': 'integration_test', **options}
    return build_report(fixture_rows() if rows is None else rows, read_windows(WINDOWS, NOW), **options)


class PsiTests(unittest.TestCase):
    def test_psi_matches_the_fixed_backtest_formula(self):
        rng = np.random.default_rng(1)
        baseline, current = rng.lognormal(4, 1, 5000), rng.lognormal(4.3, 1, 3000)
        edges = np.r_[-np.inf, np.unique(np.quantile(baseline, np.arange(1, 10) / 10)), np.inf]
        base = (np.histogram(baseline, edges)[0] + 0.5) / (len(baseline) + 5)
        cur = (np.histogram(current, edges)[0] + 0.5) / (len(current) + 5)
        self.assertAlmostEqual(psi(baseline, current), float(np.sum((cur - base) * np.log(cur / base))), places=12)
        self.assertLess(psi(baseline, rng.lognormal(4, 1, 5000)), 0.01)
        self.assertGreater(psi(baseline, current), 0.05)

    def test_noise_without_change_matches_theory_and_stays_below_the_threshold_at_1000_rows(self):
        # Yurdakul and Naranjo (2020): with no change, PSI ~ (1/n + 1/m) chi-square(B - 1), mean 0.018 here.
        rng = np.random.default_rng(3)
        values = np.array([psi(rng.standard_normal(1000), rng.standard_normal(1000)) for _ in range(400)])
        self.assertAlmostEqual(values.mean(), no_change_psi(10, 1000, 1000), delta=0.003)
        self.assertLess(values.max(), 0.10)


class ReportTests(unittest.TestCase):
    def test_small_test_db_reports_values_with_judgment_withheld(self):
        result = report()
        self.assertEqual((result['model_version'], result['baseline']['rows'], result['current']['rows']), ('1', 16, 100))
        self.assertEqual([d['field'] for d in result['distribution']], ['transaction_amount', 'risk_score', 'decision_band'])
        for entry in result['distribution']:
            self.assertIsNotNone(entry['value'])
            self.assertEqual((entry['threshold'], entry['state'], entry['level']), (0.10, 'insufficient_data', None))
        # Noise alone is expected to give 0.65 at 16 and 100 rows with 10 bins: far above both thresholds.
        self.assertAlmostEqual(result['distribution'][1]['no_change_psi'], 9 * (1 / 16 + 1 / 100), places=6)
        self.assertAlmostEqual(result['distribution'][2]['no_change_psi'], 3 * (1 / 16 + 1 / 100), places=6)
        self.assertEqual((result['decision_band_rates']['points'], result['decision_band_rates']['baseline']['rows']),
                         ([51, 71, 81], 16))
        self.assertEqual(result['psi_policy']['minimum_rows'], 1000)
        self.assertEqual(result['recall_trend'][0]['state'], 'label_pending')
        self.assertIsNone(result['recall_trend'][0]['recall_at_81'])

    def test_monitoring_run_withholds_values_for_small_windows(self):
        result = report(run_purpose='monitoring')
        self.assertEqual([(d['value'], d['state']) for d in result['distribution']], [(None, 'insufficient_data')] * 3)
        self.assertIsNone(result['decision_band_rates'])

    def test_enough_rows_are_judged_with_caution_and_action_levels(self):
        rng = np.random.default_rng(5)
        baseline = pd.Series(rng.standard_normal(2000))
        cases = {0.0: ('stable', 'within'), 0.4: ('drifted', 'caution'), 0.8: ('drifted', 'action')}
        for shift, expected in cases.items():
            entry = distribution_entry('risk_score', baseline, pd.Series(rng.standard_normal(2000) + shift),
                                       minimum_rows=1000, caution=0.10, action=0.25)
            with self.subTest(shift=shift, value=entry['value']):
                self.assertEqual((entry['state'], entry['level']), expected)
        judged = report(large_rows(0.0), run_purpose='monitoring')
        self.assertEqual([d['state'] for d in judged['distribution']], ['stable', 'stable', 'stable'])
        self.assertEqual([d['state'] for d in report(large_rows(0.8))['distribution'][:2]], ['drifted', 'drifted'])

    def test_payment_band_psi_catches_a_fivefold_block_rate_that_decile_psi_misses(self):
        # ML owner, 2026-12-21: 81+ share x5 left score PSI at 0.047. v1 validation shares (threshold-policy-bands.csv):
        # normal 96.89%, risk signal 0.69%, step-up auth 0.31%, block 2.11%.
        rng = np.random.default_rng(9)
        shares = np.array([0.96894, 0.006925, 0.003058, 0.021078])

        def scores(block_factor, n=40000):
            share = shares.copy()
            share[3] *= block_factor
            share[:3] *= (1 - share[3]) / share[:3].sum()
            band = rng.choice(4, size=n, p=share)
            low, high = np.array([0, 0.51, 0.71, 0.81]), np.array([0.51, 0.71, 0.81, 1.0])
            normal = np.minimum(rng.beta(0.6, 40, n), 0.5099)
            return pd.Series(np.where(band == 0, normal, low[band] + rng.random(n) * (high[band] - low[band])))

        policy = default_policy()
        baseline, current = scores(1), scores(5)
        decile = distribution_entry('risk_score', baseline, current, minimum_rows=1000, caution=0.10, action=0.25)
        band = distribution_entry('decision_band', baseline, current, minimum_rows=1000, caution=0.10, action=0.25,
                                  edges=band_edges(policy))
        self.assertEqual((decile['state'], band['state'], band['level']), ('stable', 'drifted', 'caution'))
        rates = band_rates(current.to_numpy(), policy)
        self.assertAlmostEqual(rates['block'], 5 * 0.021078, delta=0.005)
        # A score exactly on a point belongs to the higher band, like the payment decision.
        self.assertEqual({k: v for k, v in band_rates(np.array([0.5, 0.51, 0.71, 0.81]), policy).items() if v},
                         {'rows': 4, 'normal': 0.25, 'risk_signal': 0.25, 'step_up_auth': 0.25, 'block': 0.25})

    def test_first_scored_prediction_per_model_and_versions_are_not_pooled(self):
        rows = fixture_rows()
        result = report(rows)
        # The repeated prediction (amount 5000, score 0.99) would change both PSI values if counted.
        without_repeat = report(rows.loc[rows.prediction_id.ne(rows.prediction_id.max() - 2)])
        self.assertEqual(result['distribution'], without_repeat['distribution'])
        self.assertEqual(report(model_version='2')['baseline']['rows'], 2)

    def test_recall_states_follow_confirmed_labels_and_policy_points(self):
        pending = report(fixture_rows('review'))
        self.assertEqual(pending['recall_trend'][0]['state'], 'label_pending')  # source not allowed
        few = report(fixture_rows('review'), label_sources=['review'], minimum_recall_fraud=30)
        self.assertEqual((few['recall_trend'][0]['confirmed_fraud'], few['recall_trend'][0]['state']),
                         (25, 'insufficient_labels'))
        at_71 = report(fixture_rows('review'), label_sources=['review'], minimum_recall_fraud=20)['recall_trend'][0]
        at_66 = report(fixture_rows('review'), label_sources=['review'], minimum_recall_fraud=20,
                       policy=normalize_policy({'policy_id': 2, 'signal': 51, 'auth': 66, 'block': 81},
                                               'database'))['recall_trend'][0]
        self.assertEqual((at_71['state'], at_71['confirmed_rows']), ('available', 100))
        self.assertGreaterEqual(at_66['recall_at_71'], at_71['recall_at_71'])

    def test_report_passes_the_backend_contract(self):
        from backend.admin.drift_report import DriftReport

        for rows, options in ((None, {}), (None, {'run_purpose': 'monitoring'}), (large_rows(0.0), {}),
                              (large_rows(0.8), {'run_purpose': 'monitoring'})):
            with self.subTest(options=options):
                DriftReport.model_validate(report(rows, **options))
        DriftReport.model_validate(report(fixture_rows('review'), label_sources=['review'], minimum_recall_fraud=20))

    def test_windows_are_validated(self):
        self.assertEqual(default_windows(NOW)['current'],
                         (pd.Timestamp('2026-12-14', tz='UTC'), pd.Timestamp('2026-12-21', tz='UTC')))
        for bad in ({**WINDOWS, 'baseline_end': '2026-12-20T00:00:00Z'}, {'current_start': '2026-12-19T00:00:00Z'},
                    {**WINDOWS, 'current_start': '2026-12-18T00:00:00'},
                    {**WINDOWS, 'current_end': '2026-12-24T00:00:00Z'}):  # not 7 days
            with self.subTest(conf=bad), self.assertRaises(ValueError):
                read_windows(bad, NOW)


class FakeCursor:
    def __init__(self, rows, queries):
        self.rows, self.queries = rows, queries

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, query, params=None):
        self.queries.append((query, params))

    def fetchall(self):
        return self.rows


class FakeConnection(FakeCursor):
    def cursor(self):
        return FakeCursor(self.rows, self.queries)


class DagTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        for name in ('FRAUDOPS_DB_HOST', 'FRAUDOPS_DRIFT_PSI_THRESHOLD', 'FRAUDOPS_DRIFT_PSI_ACTION',
                     'FRAUDOPS_DRIFT_MIN_ROWS', 'FRAUDOPS_DRIFT_MIN_RECALL_FRAUD', 'FRAUDOPS_LABEL_SOURCES',
                     'FRAUDOPS_DRIFT_SCHEDULE', 'FRAUDOPS_DRIFT_BASELINE_START', 'FRAUDOPS_DRIFT_BASELINE_END'):
            os.environ.pop(name, None)

    def test_measure_reads_granted_columns_once_and_records_the_policy(self):
        from fraudops_pipeline.monitoring.drift_run import measure

        queries = []
        rows = [tuple(row) for row in fixture_rows().itertuples(index=False)]
        policy = normalize_policy({'policy_id': 1, 'signal': 51, 'auth': 71, 'block': 81}, 'database')
        result = measure({**WINDOWS, 'run_purpose': 'integration_test'}, NOW,
                         connect=lambda: FakeConnection(rows, queries), policy_reader=lambda: policy)
        select, params = queries[-1]
        # Only the two windows are read, not the span between them.
        self.assertEqual(params, (datetime(2026, 12, 11), datetime(2026, 12, 18), datetime(2026, 12, 18),
                                  datetime(2026, 12, 25)))
        for column in ('prediction_status', 'model_features', 'predicted_at', 'idempotency_key'):
            self.assertNotIn(column, select)
        self.assertEqual(len(queries), 2)  # time zone, then one SELECT
        self.assertEqual((result['score_policy'], result['run_purpose']), (policy, 'integration_test'))
        self.assertEqual({key: result['psi_policy'][key] for key in ('caution', 'action', 'minimum_rows')},
                         {'caution': 0.10, 'action': 0.25, 'minimum_rows': 1000})

    def test_fixed_baseline_from_environment_and_conf_takes_precedence(self):
        from fraudops_pipeline.monitoring.drift_run import measure

        rows = [tuple(row) for row in fixture_rows().itertuples(index=False)]
        policy = normalize_policy({'policy_id': 1, 'signal': 51, 'auth': 71, 'block': 81}, 'database')

        def run(conf):
            return measure(conf, NOW, connect=lambda: FakeConnection(rows, []), policy_reader=lambda: policy)

        with patch.dict(os.environ, {'FRAUDOPS_DRIFT_BASELINE_START': '2026-12-01T00:00:00Z',
                                     'FRAUDOPS_DRIFT_BASELINE_END': '2026-12-08T00:00:00Z'}):
            fixed = run({})
            given = run({'baseline_start': '2026-12-11T00:00:00Z', 'baseline_end': '2026-12-14T00:00:00Z'})
        self.assertEqual((fixed['baseline']['start'], fixed['current']['start'], fixed['current']['end']),
                         ('2026-12-01T00:00:00Z', '2026-12-14T00:00:00Z', '2026-12-21T00:00:00Z'))
        self.assertEqual(given['baseline']['start'], '2026-12-11T00:00:00Z')

    def test_settings_refuse_unknown_or_loose_values(self):
        from fraudops_pipeline.monitoring.drift_run import settings

        for conf in ({'minimum_rows': 10}, {'run_purpose': 'demo'}, {'baseline_days': 7}):
            with self.subTest(conf=conf), self.assertRaises(ValueError):
                settings(conf)
        defaults = settings({})
        self.assertEqual([defaults[key] for key in ('psi_caution', 'psi_action', 'minimum_rows', 'minimum_recall_fraud',
                                                     'label_sources')], [0.10, 0.25, 1000, 200, []])
        for environment in ({'FRAUDOPS_DRIFT_MIN_ROWS': '500'}, {'FRAUDOPS_DRIFT_PSI_THRESHOLD': '0.3'},
                            {'FRAUDOPS_DRIFT_PSI_ACTION': 'nan'}, {'FRAUDOPS_LABEL_SOURCES': '"review"'},
                            {'FRAUDOPS_DRIFT_SCHEDULE': '@weekly'}):  # a schedule needs a fixed baseline
            with self.subTest(environment=environment), patch.dict(os.environ, environment), \
                    self.assertRaises(ValueError):
                settings({})
        with patch.dict(os.environ, {'FRAUDOPS_DRIFT_PSI_THRESHOLD': '0.2', 'FRAUDOPS_DRIFT_PSI_ACTION': '0.3',
                                     'FRAUDOPS_DRIFT_MIN_ROWS': '2000', 'FRAUDOPS_LABEL_SOURCES': '["review"]'}):
            changed = settings({})
        self.assertEqual([changed[key] for key in ('psi_caution', 'psi_action', 'minimum_rows', 'label_sources')],
                         [0.2, 0.3, 2000, ['review']])
        with patch.dict(os.environ, {'FRAUDOPS_DRIFT_SCHEDULE': '@weekly',
                                     'FRAUDOPS_DRIFT_BASELINE_START': '2026-12-01T00:00:00Z',
                                     'FRAUDOPS_DRIFT_BASELINE_END': '2026-12-15T00:00:00Z'}):
            self.assertEqual(len(settings({})['fixed_baseline']), 2)

    def test_dag_contract(self):
        from fraudops_drift_monitor import drift_dag

        self.assertEqual(drift_dag.dag_id, 'fraudops_drift_monitor')
        self.assertEqual(sorted(drift_dag.task_ids), ['finalize_result', 'measure_distribution'])
        self.assertIsNone(drift_dag.schedule)
        self.assertEqual(drift_dag.max_active_runs, 1)


if __name__ == '__main__':
    unittest.main()
