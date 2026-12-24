"""Cause codes of failed runs, stored in status files and sent in alert mails.

A status file or a mail holds the code, the exception type and the phase. The exception message stays
in the Airflow log because it can contain transaction data or credentials.
"""

from datetime import datetime, timezone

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
