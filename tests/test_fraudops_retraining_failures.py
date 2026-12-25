"""Feedback 12-21 items 7-9, 11 and the champion reference: failure codes, retry policy, alerts, limits.

Second review (12-21 14:05): Airflow timeouts reach the request status, and a run stopped by
dagrun_timeout is reported by the DAG callback because Airflow skips its running task.
"""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'airflow' / 'dags'))
from fraudops_retraining import retraining_dag
from fraudops_pipeline.monitoring import alerts as failures
from fraudops_pipeline.requests.service import resolve_reference_version, run_service_request


def failure_context(error, run_id='manual__2026-12-21T03:00:00+00:00', task_id='fetch_transactions'):
    ti = SimpleNamespace(dag_id='fraudops_retraining', task_id=task_id, log_url='http://airflow/log/1')
    return {'ti': ti, 'dag_run': SimpleNamespace(run_id=run_id), 'exception': error}


class FakeMailer(ModuleType):
    def __init__(self, fail=False):
        super().__init__('fake_mailer')
        self.sent, self.fail = [], fail

    def send_mail(self, *, to, subject, body):
        if self.fail:
            raise OSError('smtp down')
        self.sent.append({'to': to, 'subject': subject, 'body': body})


class CauseCodeTests(unittest.TestCase):
    def test_codes_do_not_depend_on_messages(self):
        import pymysql

        cases = [(ValueError('bad request id 123'), 'input_validation'),
                 (KeyError('FRAUDOPS_TRAIN_START'), 'input_validation'),
                 (FileNotFoundError('train.parquet'), 'data_missing'),
                 (pymysql.err.OperationalError(2003, 'cannot connect'), 'db_unavailable'),
                 (TimeoutError(), 'timeout'),
                 (ConnectionResetError(), 'connection'),
                 (RuntimeError('injected DB outage'), 'unexpected')]
        for error, code in cases:
            with self.subTest(error=type(error).__name__):
                self.assertEqual(failures.classify_error(error), code)

    def test_status_fields_hold_no_exception_message(self):
        fields = failures.failure_fields(ValueError('transaction 3343244 amount 999'), 'assess')
        self.assertEqual({k: fields[k] for k in ('error_type', 'error_code', 'failed_phase')},
                         {'error_type': 'ValueError', 'error_code': 'input_validation', 'failed_phase': 'assess'})
        self.assertNotIn('3343244', json.dumps(fields))


class RetryPolicyTests(unittest.TestCase):
    def test_data_errors_fail_without_retry(self):
        from airflow.exceptions import AirflowFailException

        def bad_request():
            raise ValueError('request_id must be a nonempty string')

        with self.assertRaises(AirflowFailException) as raised:
            failures.run_with_retry_policy('check_data', bad_request)
        self.assertIsInstance(raised.exception.__cause__, ValueError)

    def test_connection_and_unknown_errors_keep_task_retry(self):
        for error in (ConnectionRefusedError(), RuntimeError('injected DB outage')):
            def outage(error=error):
                raise error

            with self.subTest(error=type(error).__name__), self.assertRaises(type(error)):
                failures.run_with_retry_policy('fetch_transactions', outage)


class FinalFailureAlertTests(unittest.TestCase):
    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.mailer = FakeMailer()
        modules = patch.dict(sys.modules, {'fake_mailer': self.mailer})
        environment = patch.dict(os.environ, {'FRAUDOPS_MAILER_MODULE': 'fake_mailer',
                                              'FRAUDOPS_ALERT_EMAIL_TO': 'ops@example.test',
                                              'FRAUDOPS_RETRAIN_OUTPUT': self.work.name})
        for item in (modules, environment):
            item.start()
            self.addCleanup(item.stop)

    def test_one_mail_per_run_with_required_fields_only(self):
        from airflow.exceptions import AirflowFailException

        try:
            raise AirflowFailException('check_data failed') from ValueError('label row 3343244 secret')
        except AirflowFailException as error:
            context = failure_context(error, task_id='check_data')
        failures.notify_final_failure(context)
        failures.notify_final_failure(context)  # a repeated callback for the same run
        self.assertEqual(len(self.mailer.sent), 1)
        mail = self.mailer.sent[0]
        self.assertEqual(mail['to'], 'ops@example.test')
        self.assertIn('[FraudOps 파이프라인 장애]', mail['subject'])
        for field in ('fraudops_retraining', 'manual__2026-12-21T03:00:00+00:00', 'check_data',
                      'input_validation', 'ValueError', 'http://airflow/log/1'):
            self.assertIn(field, mail['body'])
        self.assertNotIn('3343244', mail['subject'] + mail['body'])
        self.assertNotIn('secret', mail['subject'] + mail['body'])

    def test_another_run_sends_its_own_mail(self):
        failures.notify_final_failure(failure_context(RuntimeError(), run_id='run-a'))
        failures.notify_final_failure(failure_context(RuntimeError(), run_id='run-b'))
        self.assertEqual(len(self.mailer.sent), 2)

    def test_mail_failure_is_logged_and_never_raised(self):
        sys.modules['fake_mailer'] = FakeMailer(fail=True)
        with self.assertLogs(failures.LOGGER, 'ERROR') as logs:
            failures.notify_final_failure(failure_context(RuntimeError()))
        self.assertIn('alert_failed error_type=OSError', logs.output[0])

    def test_failed_send_gives_the_claim_back_for_a_later_callback(self):
        sys.modules['fake_mailer'] = FakeMailer(fail=True)
        with self.assertLogs(failures.LOGGER, 'ERROR'):
            failures.notify_final_failure(failure_context(RuntimeError(), run_id='run-retry'))
        sys.modules['fake_mailer'] = self.mailer
        failures.notify_final_failure(failure_context(RuntimeError(), run_id='run-retry'))
        self.assertEqual(len(self.mailer.sent), 1)

    def test_missing_recipient_or_mailer_sends_nothing(self):
        for variable in ('FRAUDOPS_ALERT_EMAIL_TO', 'FRAUDOPS_MAILER_MODULE'):
            with self.subTest(missing=variable), patch.dict(os.environ, {variable: ''}):
                if variable == 'FRAUDOPS_MAILER_MODULE':
                    os.environ[variable] = 'module_that_is_not_deployed'
                with self.assertLogs(failures.LOGGER, 'WARNING'):
                    failures.notify_final_failure(failure_context(RuntimeError(), run_id=f'run-{variable}'))
        self.assertEqual(self.mailer.sent, [])


class RunFailureCallbackTests(unittest.TestCase):
    """DAG on_failure_callback with the two context shapes of Airflow 3.1 dag_processing/processor.py."""

    def setUp(self):
        self.work = TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.mailer = FakeMailer()
        modules = patch.dict(sys.modules, {'fake_mailer': self.mailer})
        environment = patch.dict(os.environ, {'FRAUDOPS_MAILER_MODULE': 'fake_mailer',
                                              'FRAUDOPS_ALERT_EMAIL_TO': 'ops@example.test',
                                              'FRAUDOPS_RETRAIN_OUTPUT': self.work.name})
        for item in (modules, environment):
            item.start()
            self.addCleanup(item.stop)

    def running_request(self, run_id, state='running'):
        import hashlib

        folder = Path(self.work.name) / 'service-requests' / hashlib.sha256(b'backend-9').hexdigest()[:24]
        folder.mkdir(parents=True)
        status = folder / 'status.json'
        status.write_text(json.dumps({'request_id': 'backend-9', 'dag_run_ids': [run_id], 'state': state,
                                      'phase': 'execute'}), encoding='utf-8')
        return status

    def timed_out_context(self, run_id):
        ti = SimpleNamespace(dag_id='fraudops_retraining', task_id='train_candidate', log_url='http://airflow/log/9')
        dag_run = SimpleNamespace(run_id=run_id, conf={'service_request': {'request_id': 'backend-9'}})
        return {'ti': ti, 'dag_run': dag_run, 'reason': 'timed_out'}

    def test_timed_out_run_marks_the_request_failed_and_sends_one_mail(self):
        status_path = self.running_request('run-timeout')
        failures.notify_run_failure(self.timed_out_context('run-timeout'))
        failures.notify_run_failure(self.timed_out_context('run-timeout'))
        status = json.loads(status_path.read_text(encoding='utf-8'))
        self.assertEqual((status['state'], status['error_code'], status['error_type'], status['failed_phase']),
                         ('failed', 'timeout', 'DagRunTimeout', 'train_candidate'))
        self.assertEqual(len(self.mailer.sent), 1)
        mail = self.mailer.sent[0]
        self.assertIn('timeout', mail['subject'])
        for field in ('전체 실행 시간 제한', 'run-timeout', 'train_candidate', 'http://airflow/log/9'):
            self.assertIn(field, mail['body'])

    def test_finished_request_and_other_runs_are_not_rewritten(self):
        status_path = self.running_request('run-earlier', state='completed')
        failures.notify_run_failure(self.timed_out_context('run-earlier'))
        self.assertEqual(json.loads(status_path.read_text(encoding='utf-8'))['state'], 'completed')
        self.assertFalse(failures.mark_interrupted_request(
            {'service_request': {'request_id': 'backend-9'}}, 'run-other', {}))

    def test_minimal_context_without_task_still_alerts(self):
        context = {'dag': SimpleNamespace(dag_id='fraudops_retraining'), 'run_id': 'run-minimal',
                   'reason': 'timed_out'}
        failures.notify_run_failure(context)
        self.assertEqual(len(self.mailer.sent), 1)
        self.assertIn('실패 작업: dag_run', self.mailer.sent[0]['body'])

    def test_task_failures_are_left_to_the_task_callback(self):
        context = {**self.timed_out_context('run-task'), 'reason': 'task_failure'}
        failures.notify_run_failure(context)
        self.assertEqual(self.mailer.sent, [])


class TeamMailerTests(unittest.TestCase):
    def test_default_sender_is_the_shared_backend_smtp_function(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        from backend.smtp_mail import send_mail

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('FRAUDOPS_MAILER_MODULE', None)
            self.assertIs(failures._load_sender(), send_mail)

    def test_smtp_setting_error_is_logged_and_state_kept(self):
        sys.path.insert(0, str(ROOT))
        self.addCleanup(sys.path.remove, str(ROOT))
        with TemporaryDirectory() as directory, patch.dict(os.environ, {
                'FRAUDOPS_ALERT_EMAIL_TO': 'ops@example.test', 'FRAUDOPS_RETRAIN_OUTPUT': directory,
                'FRAUDOPS_SMTP_HOST': ''}):
            os.environ.pop('FRAUDOPS_MAILER_MODULE', None)
            with self.assertLogs(failures.LOGGER, 'ERROR') as logs:
                failures.notify_final_failure(failure_context(RuntimeError(), run_id='run-smtp'))
        self.assertIn('alert_failed error_type=OSError', logs.output[0])


class DagLimitTests(unittest.TestCase):
    def test_every_task_has_a_time_limit_and_the_run_has_one(self):
        self.assertIsNotNone(retraining_dag.dagrun_timeout)
        for task in retraining_dag.tasks:
            with self.subTest(task=task.task_id):
                if task.task_id != 'choose_training_path':
                    self.assertIsNotNone(task.execution_timeout)
                self.assertIn(failures.notify_final_failure, list(task.on_failure_callback or []))
        for task_id in ('fetch_transactions', 'check_data', 'train_candidate'):
            self.assertEqual(retraining_dag.get_task(task_id).retries, 1)

    def test_run_limit_outlasts_every_task_attempt_and_has_a_dag_callback(self):
        from datetime import timedelta

        longest = timedelta()
        for task_id in ('fetch_transactions', 'check_data', 'train_candidate'):
            task = retraining_dag.get_task(task_id)
            longest += (task.retries + 1) * task.execution_timeout + task.retries * task.retry_delay
        longest += retraining_dag.get_task('finalize_result').execution_timeout
        self.assertEqual(longest, timedelta(minutes=178))
        self.assertGreater(retraining_dag.dagrun_timeout, longest)
        callbacks = retraining_dag.on_failure_callback
        self.assertIn(failures.notify_run_failure, callbacks if isinstance(callbacks, list) else [callbacks])


class ReferenceVersionTests(unittest.TestCase):
    def test_numbers_pin_and_champion_reads_the_alias_once(self):
        self.assertEqual(resolve_reference_version('1'), '1')
        self.assertIsNone(resolve_reference_version(None))
        self.assertEqual(resolve_reference_version('champion', {'reference_version': '2'}), '2')
        with self.assertRaises(ValueError):
            resolve_reference_version('latest')
        client = SimpleNamespace(get_model_version_by_alias=lambda name, alias: SimpleNamespace(version=3))
        with patch.dict(os.environ, {'MLFLOW_TRACKING_URI': 'http://mlflow.test',
                                     'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}), \
                patch('mlflow.set_tracking_uri'), patch('mlflow.MlflowClient', return_value=client):
            from fraudops_pipeline.rules.team_ml import use_ml_source

            use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
            self.assertEqual(resolve_reference_version('champion'), '3')


class ServiceFailureStatusTests(unittest.TestCase):
    def test_failed_query_records_cause_code_and_phase(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}):
            settings = {'train_start': '2026-12-01T00:00:00Z', 'train_end': '2026-12-04T00:00:00Z',
                        'calibration_end': '2026-12-05T00:00:00Z', 'evaluation_end': '2026-12-06T00:00:00Z',
                        'new_after': '2026-12-02T12:00:00Z', 'label_sources': ['review']}
            request = {'request_id': 'backend-4', 'selected_transaction_ids': [4], 'reason': 'review',
                       'as_of_time': '2026-12-08T00:00:00Z'}

            def outage(*_):
                raise ConnectionRefusedError('db host 10.0.0.1 refused')

            with self.assertRaises(ConnectionRefusedError):
                run_service_request(request, Path(directory), run_id='fixture-run', settings=settings,
                                    row_loader=outage, phase='fetch')
            status = json.loads(next(Path(directory).glob('service-requests/*/status.json')).read_text())
        self.assertEqual((status['state'], status['error_code'], status['failed_phase'], status['error_type']),
                         ('failed', 'connection', 'fetch', 'ConnectionRefusedError'))
        self.assertNotIn('10.0.0.1', json.dumps(status))


class TimeoutStatusTests(unittest.TestCase):
    """AirflowTaskTimeout derives from BaseException, so `except Exception` never recorded it."""

    def test_service_request_timeout_is_recorded_as_failed(self):
        from airflow.exceptions import AirflowTaskTimeout

        with TemporaryDirectory() as directory, patch.dict(os.environ, {'FRAUDOPS_ML_SOURCE': str(ROOT / 'ml')}):
            settings = {'train_start': '2026-12-01T00:00:00Z', 'train_end': '2026-12-04T00:00:00Z',
                        'calibration_end': '2026-12-05T00:00:00Z', 'evaluation_end': '2026-12-06T00:00:00Z',
                        'new_after': '2026-12-02T12:00:00Z', 'label_sources': ['review']}
            request = {'request_id': 'backend-5', 'selected_transaction_ids': [5], 'reason': 'review',
                       'as_of_time': '2026-12-08T00:00:00Z'}

            def stuck(*_):
                raise AirflowTaskTimeout()

            with self.assertRaises(AirflowTaskTimeout):
                run_service_request(request, Path(directory), run_id='timeout-run', settings=settings,
                                    row_loader=stuck, phase='fetch')
            status = json.loads(next(Path(directory).glob('service-requests/*/status.json')).read_text())
        self.assertEqual((status['state'], status['error_code'], status['failed_phase'], status['error_type']),
                         ('failed', 'timeout', 'fetch', 'AirflowTaskTimeout'))

    def test_admin_request_timeout_is_recorded_as_failed(self):
        from airflow.exceptions import AirflowTaskTimeout
        from fraudops_pipeline.requests import admin

        payload = {'request_id': 'admin-5', 'transaction_ids': [5], 'id_namespace': 'snapshot_transaction_id'}
        with TemporaryDirectory() as directory, \
                patch.object(admin, 'snapshot_paths', return_value=({}, 'parquet')), \
                patch.object(admin, 'selected_transactions', side_effect=AirflowTaskTimeout()):
            with self.assertRaises(AirflowTaskTimeout):
                admin.run_admin_request(Path(directory), Path(directory), payload, 10, run_id='timeout-run')
            status = json.loads(next(Path(directory).glob('admin-requests/*/status.json')).read_text())
        self.assertEqual((status['state'], status['error_code'], status['failed_phase']),
                         ('failed', 'timeout', 'admin_request'))


if __name__ == '__main__':
    unittest.main()
