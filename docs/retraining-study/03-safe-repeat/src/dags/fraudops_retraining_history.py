"""Remember what the last completed retraining used, so the next request counts only labels it has not seen.

Before this module the start of "new labels" (FRAUDOPS_NEW_LABELS_AFTER) and the split dates were fixed
environment values. Someone had to move them after every retraining; otherwise the same labels were counted
as new again and every request trained again.

One row per request is kept in retraining_history (database/016_retraining_history_windows.sql):
- begin() fixes the windows of a request once. A retry of the same request reads the same row back.
- finish() stores the outcome. Only 'completed' moves the starting point of the next request; a skipped or
  failed request leaves its labels to be counted next time.
- reconcile() repairs rows left 'running' by a killed worker from the status.json that the request wrote.
"""

from datetime import timedelta
import hashlib
import json
import logging
import os
from pathlib import Path

import pandas as pd

LOGGER = logging.getLogger(__name__)
FINAL = ('completed', 'skipped')
CALIBRATION_DAYS, EVALUATION_DAYS = 16, 21      # same lengths as the agreed 146-161 / 162-182 split


def history_enabled():
    return os.getenv('FRAUDOPS_RETRAIN_HISTORY', 'off') == 'on'


def connect():
    import pymysql

    return pymysql.connect(
        host=os.environ['FRAUDOPS_DB_HOST'], port=int(os.getenv('FRAUDOPS_DB_PORT', '3306')),
        # A separate account: the retraining reader keeps SELECT only, this one may write one table.
        user=os.environ['FRAUDOPS_HISTORY_DB_USER'], password=os.environ['FRAUDOPS_HISTORY_DB_PASSWORD'],
        database=os.getenv('FRAUDOPS_DB_NAME', 'fraudops'), charset='utf8mb4', connect_timeout=10,
        read_timeout=30, init_command="SET time_zone = '+00:00'", autocommit=False)


def naive_utc(value):
    return pd.Timestamp(value).tz_convert('UTC').tz_localize(None).to_pydatetime()


def text_utc(value):
    return None if value is None else pd.Timestamp(value, tz='UTC').isoformat()


def rolling_windows(as_of_time, settings, label_delay_days):
    """Move the three splits with the request: everything older than the label delay is usable."""
    end = pd.Timestamp(as_of_time).tz_convert('UTC').normalize() - timedelta(days=label_delay_days)
    calibration_end = end - timedelta(days=EVALUATION_DAYS)
    train_end = calibration_end - timedelta(days=CALIBRATION_DAYS)
    if train_end <= pd.Timestamp(settings['train_start']):
        raise ValueError('Not enough confirmed days for training, selection and evaluation')
    return {'train_end': train_end.isoformat(), 'calibration_end': calibration_end.isoformat(),
            'evaluation_end': end.isoformat()}


def begin(connection, request_id, run_id, as_of_time, settings, label_delay_days, *, first_task):
    """Return the settings of this request, fixed at its first attempt."""
    with connection.cursor() as cursor:
        cursor.execute('SELECT settings FROM retraining_history WHERE request_id=%s FOR UPDATE', (request_id,))
        row = cursor.fetchone()
        if row is not None:
            if first_task:
                # Only an unfinished request is a new attempt; resending a finished one leaves its row as it is.
                cursor.execute("UPDATE retraining_history SET attempts=attempts+1, run_status='running', reason=NULL, "
                               "finished_at=NULL WHERE request_id=%s AND run_status NOT IN ('completed','skipped')",
                               (request_id,))
            connection.commit()
            return json.loads(row[0])
        cursor.execute("SELECT run_id, train_end, label_cutoff FROM retraining_history WHERE run_status='completed' "
                       'ORDER BY label_cutoff DESC, retraining_id DESC LIMIT 1 FOR UPDATE')
        last = cursor.fetchone()
        fixed = {**settings, **rolling_windows(as_of_time, settings, label_delay_days), 'previous_train_end': None}
        if last is not None:
            fixed.update(previous_train_end=text_utc(last[1]), new_after=text_utc(last[2]))
        cursor.execute(
            'INSERT INTO retraining_history (request_id, run_id, run_status, started_at, train_end, label_cutoff, '
            'previous_run_id, settings, attempts) VALUES (%s,%s,%s,UTC_TIMESTAMP(6),%s,%s,%s,%s,1)',
            (request_id, run_id, 'running', naive_utc(fixed['train_end']), naive_utc(as_of_time),
             last[0] if last else None, json.dumps(fixed)))
    connection.commit()
    return fixed


def finish(connection, request_id, status):
    """Store the outcome. Repeating the call with the same status changes nothing."""
    comparison = status.get('comparison') or {}
    metrics = {'counts': status.get('counts'), 'missing': status.get('missing'),
               'decision': comparison.get('decision'), 'selected': comparison.get('selected'),
               'approved': comparison.get('approved'), 'reference_version': comparison.get('reference_version')}
    with connection.cursor() as cursor:
        cursor.execute(
            'UPDATE retraining_history SET run_status=%s, reason=%s, metrics=%s, comparison_key=%s, '
            'finished_at=UTC_TIMESTAMP(6) '
            "WHERE request_id=%s AND run_status NOT IN ('completed','skipped')",
            (status['state'], status.get('reason') or status.get('error_code'), json.dumps(metrics),
             status.get('comparison_key'), request_id))
        changed = cursor.rowcount
    connection.commit()
    return bool(changed)


def request_status(output_root, request_id):
    key = hashlib.sha256(request_id.encode()).hexdigest()[:24]
    path = Path(output_root) / 'service-requests' / key / 'status.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def reconcile(connection, output_root):
    """Close rows whose request finished although the worker died before finish()."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT request_id FROM retraining_history WHERE run_status IN ('running','failed')")
        open_requests = [row[0] for row in cursor.fetchall()]
    connection.commit()
    repaired = []
    for request_id in open_requests:
        status = request_status(output_root, request_id)
        if status and status.get('state') in FINAL and finish(connection, request_id, status):
            LOGGER.warning('history repaired request_id=%s state=%s', request_id, status['state'])
            repaired.append(request_id)
    return repaired


def run_with_history(payload, output_root, *, run_id, candidate_model, phase, runner, settings, connector=connect):
    """Wrap one phase of a service request with the history row of that request."""
    delay = int(os.environ['FRAUDOPS_LABEL_DELAY_DAYS'])
    connection = connector()
    try:
        if phase == 'fetch':
            reconcile(connection, output_root)
        fixed = begin(connection, payload['request_id'], run_id, payload['as_of_time'], settings, delay,
                      first_task=phase == 'fetch')
        try:
            status = runner(payload, output_root, run_id=run_id, candidate_model=candidate_model, phase=phase,
                            settings=fixed)
        except Exception as error:
            from filelock import Timeout
            from fraudops_retraining_failures import classify_error

            if isinstance(error, Timeout):  # another worker holds this request; its row is not ours to close
                raise
            try:  # the original error is what the operator needs; a second failure here must not replace it
                finish(connection, payload['request_id'], {'state': 'failed', 'error_code': classify_error(error)})
            except Exception as second:
                LOGGER.error('history_not_updated error_type=%s', type(second).__name__)
            raise
        if status['state'] in FINAL:
            finish(connection, payload['request_id'], status)
        return status
    finally:
        connection.close()
