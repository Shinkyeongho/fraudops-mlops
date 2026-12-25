"""The mail of a drift monitor run: only at the action level, once per run, never at the cost of the report."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_pipeline.monitoring import drift_notice


def report(level='action', **changes):
    pending = {'state': 'label_pending', 'recall_at_71': None, 'recall_at_81': None}
    window = {'start': '2026-12-11T00:00:00Z', 'end': '2026-12-18T00:00:00Z', 'rows': 1200}
    return {'model_version': '1', 'run_purpose': 'monitoring', 'baseline': window, 'current': window,
            'distribution': [{'field': 'transaction_amount', 'value': 0.01, 'level': 'within'},
                             {'field': 'risk_score', 'value': 0.3123, 'level': level}],
            'psi_policy': {'action': 0.25}, 'recall_trend': [pending], **changes}


class DriftNoticeTests(unittest.TestCase):
    def setUp(self):
        self.mails = []
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {'FRAUDOPS_ALERT_EMAIL_TO': 'ops@example.test',
                                              'FRAUDOPS_RETRAIN_OUTPUT': directory.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.send_with(lambda **mail: self.mails.append(mail))

    def send_with(self, sender):
        mailer = patch('fraudops_pipeline.monitoring.alerts._load_sender', return_value=sender)
        mailer.start()
        self.addCleanup(mailer.stop)

    def test_action_level_sends_one_mail_that_names_what_changed(self):
        self.assertTrue(drift_notice.notify_action_level(report(), 'run-1'))
        self.assertFalse(drift_notice.notify_action_level(report(), 'run-1'))  # the task ran again
        self.assertEqual(len(self.mails), 1)
        body = self.mails[0]['body']
        for text in ('위험 점수: PSI 0.3123', 'PSI 0.25', '1,200건', 'Run ID: run-1', '자동으로 재학습하지 않습니다'):
            self.assertIn(text, body)
        self.assertNotIn('거래 금액', body)  # it stayed within the limit

    def test_mail_carries_the_recall_once_labels_allow_it(self):
        measured = {'state': 'available', 'recall_at_71': 0.451, 'recall_at_81': 0.3}
        drift_notice.notify_action_level(report(recall_trend=[measured]), 'run-1')
        self.assertIn('추가 인증 기준 이상 45.1%, 차단 기준 이상 30.0%', self.mails[0]['body'])

    def test_no_mail_below_the_action_level_or_from_an_integration_test(self):
        for quiet in (report('caution'), report(None), report(run_purpose='integration_test')):
            self.assertFalse(drift_notice.notify_action_level(quiet, 'run-1'))
        self.assertEqual(self.mails, [])

    def test_failed_mail_is_logged_and_can_be_sent_again(self):
        def refuse(**_):
            raise OSError('smtp down')

        self.send_with(refuse)
        with self.assertLogs(drift_notice.LOGGER, 'ERROR') as logs:
            self.assertFalse(drift_notice.notify_action_level(report(), 'run-1'))
        self.assertIn('error_type=OSError', logs.output[0])
        self.send_with(lambda **mail: self.mails.append(mail))
        self.assertTrue(drift_notice.notify_action_level(report(), 'run-1'))

    def test_failure_alert_of_the_same_run_is_not_blocked(self):
        from fraudops_pipeline.monitoring import alerts

        drift_notice.notify_action_level(report(), 'run-1')
        ti = SimpleNamespace(dag_id='fraudops_drift_monitor', task_id='finalize_result', log_url=None)
        alerts.notify_final_failure({'dag_run': SimpleNamespace(run_id='run-1'), 'ti': ti,
                                     'exception': RuntimeError('stopped')})
        self.assertEqual(len(self.mails), 2)

    def test_monitor_returns_the_report_unchanged(self):
        import fraudops_drift_monitor

        context = {'dag_run': SimpleNamespace(run_id='run-1')}
        task = fraudops_drift_monitor.drift_dag.get_task('finalize_result')
        with patch.object(fraudops_drift_monitor, 'get_current_context', return_value=context):
            self.assertEqual(task.python_callable(report()), report())
        self.assertEqual(len(self.mails), 1)


if __name__ == '__main__':
    unittest.main()
