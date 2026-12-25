"""Failure handling shared by the retraining DAG: cause codes, retry policy and final-failure alerts.

Rules (feedback 12-21 items 7, 9, 11):
- Data and request errors fail immediately; retrying cannot fix them.
- Connection, timeout and other runtime errors keep the task's configured retry.
- Only the final failure of a run sends one alert. A failed alert is logged, never changes the
  task's original failed state, and gives its claim back so a later callback of the run can retry.
- A run stopped by dagrun_timeout is reported by the DAG callback: Airflow skips its running task,
  so no task callback runs and the request status is set to failed here.
- Status files and alerts record a cause code, the exception type and the phase.
  They never include the exception message, transaction contents, labels or credentials.
"""

from datetime import datetime, timezone
import importlib
import json
import logging
import os
from pathlib import Path

LOGGER = logging.getLogger(__name__)

# Cause codes written to status.json and to the alert mail.
INPUT_VALIDATION = 'input_validation'   # request, snapshot or schema contract violated
DATA_MISSING = 'data_missing'           # required file or column not found
REQUEST_LOCKED = 'request_locked'       # the same request is already running
DB_UNAVAILABLE = 'db_unavailable'       # MySQL connection or query failure
REGISTRY_UNAVAILABLE = 'registry_unavailable'  # MLflow Tracking/Registry failure
TIMEOUT = 'timeout'
CONNECTION = 'connection'
UNEXPECTED = 'unexpected'

NON_RETRYABLE = {INPUT_VALIDATION, DATA_MISSING}


def classify_error(error):
    """Return a stable cause code for an exception without reading its message."""
    module = type(error).__module__ or ''
    names = {klass.__name__ for klass in type(error).__mro__}
    if 'Timeout' in names and module.startswith('filelock'):
        return REQUEST_LOCKED
    if module.startswith('pymysql') or module.startswith('sqlalchemy'):
        return DB_UNAVAILABLE
    if module.startswith('mlflow'):
        return REGISTRY_UNAVAILABLE
    if 'ScoreError' in names:  # ml/serving/predictor.py: input contract, sample score or bundle hash check failed
        return INPUT_VALIDATION
    if isinstance(error, TimeoutError) or 'AirflowTaskTimeout' in names:
        return TIMEOUT
    if isinstance(error, (FileNotFoundError, NotADirectoryError)):
        return DATA_MISSING
    if isinstance(error, (ConnectionError, OSError)):
        return CONNECTION
    if isinstance(error, (ValueError, TypeError, KeyError, IndexError)):
        return INPUT_VALIDATION
    return UNEXPECTED


def failure_fields(error, phase):
    """Fields stored with a failed status; safe to show to administrators."""
    return {'error_type': type(error).__name__, 'error_code': classify_error(error), 'failed_phase': phase,
            'failed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}


def _fail_exception():
    try:
        from airflow.sdk.exceptions import AirflowFailException
    except ImportError:  # Airflow 3.1 keeps the class in airflow.exceptions
        from airflow.exceptions import AirflowFailException
    return AirflowFailException


def run_with_retry_policy(phase, function, *args, **kwargs):
    """Run a task body; data errors stop at once, every other error keeps the task retry."""
    try:
        return function(*args, **kwargs)
    except Exception as error:
        code = classify_error(error)
        LOGGER.error('phase=%s error_code=%s error_type=%s retryable=%s',
                     phase, code, type(error).__name__, code not in NON_RETRYABLE)
        if code in NON_RETRYABLE:
            raise _fail_exception()(f'{phase} failed with {code} ({type(error).__name__}); not retried') from error
        raise


def _load_sender():
    """Return backend.smtp_mail.send_mail(*, to, subject, body) shipped in the Airflow runtime image (cf6dce6)."""
    module_name = os.getenv('FRAUDOPS_MAILER_MODULE', 'backend.smtp_mail')
    try:
        return importlib.import_module(module_name).send_mail
    except (ImportError, AttributeError):
        return None


def _original_error(context):
    error = context.get('exception')
    while error is not None and type(error).__name__ == 'AirflowFailException' and error.__cause__ is not None:
        error = error.__cause__
    return error


def _claim_alert(run_id):
    """Create one marker per run so a run sends at most one alert, even if callbacks repeat.

    Returns the marker path (None when no output folder is configured), or False when another
    callback of the same run already claimed it.
    """
    root = os.getenv('FRAUDOPS_RETRAIN_OUTPUT')
    if not root:
        return None
    import hashlib

    marker = Path(root) / 'failure-alerts' / f'{hashlib.sha256(run_id.encode()).hexdigest()[:24]}.sent'
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return False
    return marker


def _alert_text(*, dag_id, run_id, task_id, fields, log_url, lead):
    subject = f'[FraudOps 파이프라인 장애] {dag_id} 최종 실패 · {fields["error_code"]}'
    body = '\n'.join([
        lead,
        f'DAG ID: {dag_id}',
        f'Run ID: {run_id}',
        f'실패 작업: {task_id}',
        f'원인 코드: {fields["error_code"]}',
        f'오류 종류: {fields["error_type"]}',
        f'실패 시각(UTC): {fields["failed_at"]}',
        f'로그: {log_url or "(Airflow 화면에서 확인)"}',
        '',
        '조치 후 같은 요청으로 다시 실행하면 저장된 조회 결과를 재사용합니다.',
    ])
    return subject, body


def build_alert(context):
    ti = context['ti']
    error = _original_error(context)
    fields = failure_fields(error, ti.task_id) if error is not None else {
        'error_type': 'unknown', 'error_code': UNEXPECTED, 'failed_phase': ti.task_id,
        'failed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    return _alert_text(dag_id=ti.dag_id, run_id=context['dag_run'].run_id, task_id=ti.task_id, fields=fields,
                       log_url=getattr(ti, 'log_url', None), lead='재학습 DAG가 자동 재시도 후 최종 실패했습니다.')


def _send_once(run_id, make_alert):
    """Send one alert per run. A failed send gives the claim back so a later callback can retry."""
    recipient = os.getenv('FRAUDOPS_ALERT_EMAIL_TO')
    send_mail = _load_sender()
    if not recipient or send_mail is None:
        LOGGER.warning('alert_not_sent run_id=%s reason=%s', run_id,
                       'recipient_not_configured' if not recipient else 'mailer_not_available')
        return False
    marker = _claim_alert(run_id)
    if marker is False:
        LOGGER.info('alert_already_sent run_id=%s', run_id)
        return False
    try:
        subject, body = make_alert()
        send_mail(to=recipient, subject=subject, body=body)
    except Exception:
        if marker:
            marker.unlink(missing_ok=True)
        raise
    return True


def notify_final_failure(context):
    """Task on_failure_callback. Airflow calls it only after the last retry has failed."""
    try:
        run_id = context['dag_run'].run_id
        if _send_once(run_id, lambda: build_alert(context)):
            LOGGER.info('alert_sent run_id=%s task=%s', run_id, context['ti'].task_id)
    except Exception as error:  # an alert failure must not mask the original task failure
        LOGGER.error('alert_failed error_type=%s', type(error).__name__)


def _request_status_path(conf):
    """status.json of the service or admin request a run works on, or None for snapshot runs."""
    import hashlib

    root = os.getenv('FRAUDOPS_RETRAIN_OUTPUT')
    for key, folder in (('service_request', 'service-requests'), ('admin_request', 'admin-requests')):
        payload = conf.get(key)
        request_id = payload.get('request_id') if isinstance(payload, dict) else None
        if root and isinstance(request_id, str):
            return Path(root) / folder / hashlib.sha256(request_id.encode()).hexdigest()[:24] / 'status.json'
    return None


def mark_interrupted_request(conf, run_id, fields):
    """Record a run that Airflow stopped from outside. Its task never reached an except block."""
    from fraudops_retraining_admin import write_status

    path = _request_status_path(conf or {})
    if path is None or not path.exists():
        return False
    status = json.loads(path.read_text(encoding='utf-8'))
    if status.get('state') != 'running' or run_id not in status.get('dag_run_ids', []):
        return False
    status.update(state='failed', **fields)
    write_status(path, status)
    return True


def notify_run_failure(context):
    """DAG on_failure_callback for runs that no task failure callback reports.

    When dagrun_timeout passes, Airflow 3.1 marks the running task skipped (not failed), so
    notify_final_failure never runs and the request status would stay running. Task failures
    (reason task_failure) are left to notify_final_failure, which still has the exception.
    """
    try:
        reason = context.get('reason')
        if reason == 'task_failure':
            return
        dag_run, ti = context.get('dag_run'), context.get('ti')
        run_id = dag_run.run_id if dag_run is not None else context.get('run_id')
        dag_id = ti.dag_id if ti is not None else getattr(context.get('dag'), 'dag_id', 'fraudops_retraining')
        task_id = ti.task_id if ti is not None else 'dag_run'
        fields = {'error_type': 'DagRunTimeout' if reason == 'timed_out' else 'DagRunFailure',
                  'error_code': TIMEOUT if reason == 'timed_out' else UNEXPECTED, 'failed_phase': task_id,
                  'failed_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        if dag_run is not None and mark_interrupted_request(getattr(dag_run, 'conf', None), run_id, fields):
            LOGGER.info('request_marked_failed run_id=%s reason=%s', run_id, reason)
        lead = ('재학습 DAG가 전체 실행 시간 제한을 넘겨 중단됐습니다.' if reason == 'timed_out'
                else '재학습 DAG 실행이 실패로 끝났습니다.')
        alert = lambda: _alert_text(dag_id=dag_id, run_id=run_id, task_id=task_id, fields=fields,  # noqa: E731
                                    log_url=getattr(ti, 'log_url', None), lead=lead)
        if _send_once(run_id, alert):
            LOGGER.info('alert_sent run_id=%s reason=%s', run_id, reason)
    except Exception as error:  # a callback failure must not hide the run failure
        LOGGER.error('alert_failed error_type=%s', type(error).__name__)
