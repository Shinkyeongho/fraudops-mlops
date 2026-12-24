"""Operational drift monitor: amount, score and payment-band PSI per serving model, recall once labels exist.

The backend reads the return value of finalize_result (GET /admin/monitoring/drift); see
docs/drift-monitoring-handoff.md. Settings, all optional:

DAG conf             baseline_start/baseline_end, current_start/current_end (UTC ISO with offset; the
                     current window is exactly 7 days),
                     model_version, run_purpose ('monitoring' or 'integration_test': a small test DB
                     reports values with the judgment withheld)
environment          FRAUDOPS_DRIFT_PSI_THRESHOLD (default 0.10, drifted), FRAUDOPS_DRIFT_PSI_ACTION
                     (default 0.25), FRAUDOPS_DRIFT_MIN_ROWS (default 1000, never lower),
                     FRAUDOPS_DRIFT_MIN_RECALL_FRAUD (default 200),
                     FRAUDOPS_DRIFT_BASELINE_START/END (fixed baseline, e.g. the first weeks after the
                     serving model went live; required with a schedule; unset: the week before; conf wins),
                     FRAUDOPS_LABEL_SOURCES (JSON list; unset: labels count as pending),
                     FRAUDOPS_DRIFT_SCHEDULE (cron or preset; unset: manual runs only)
The reasons for these values: docs/evaluation/feedback-round-1/drift-monitor/README.md.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import os

from airflow.sdk import dag, get_current_context, task
from fraudops_retraining_failures import notify_final_failure, run_with_retry_policy

LOGGER = logging.getLogger(__name__)
PURPOSES = ('monitoring', 'integration_test')
CONF_KEYS = {'baseline_start', 'baseline_end', 'current_start', 'current_end', 'model_version', 'run_purpose'}
# Below 1,000 rows per window, PSI from sampling noise alone reaches 0.10 too often (README, simulation).
MINIMUM_ROWS_FLOOR = 1000


def positive_number(name, value, kind):
    try:
        number = kind(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f'{name} must be a positive number') from error
    if not number > 0:
        raise ValueError(f'{name} must be a positive number')
    return number


def settings(conf):
    """Validate the run settings before reading the database."""
    unknown = set(conf) - CONF_KEYS
    if unknown:
        raise ValueError(f'Unknown drift monitor settings: {sorted(unknown)}')
    purpose = conf.get('run_purpose', 'monitoring')
    if purpose not in PURPOSES:
        raise ValueError(f'run_purpose must be one of {PURPOSES}')
    minimum = positive_number('FRAUDOPS_DRIFT_MIN_ROWS', os.getenv('FRAUDOPS_DRIFT_MIN_ROWS', 1000), int)
    if minimum < MINIMUM_ROWS_FLOOR:
        raise ValueError(f'FRAUDOPS_DRIFT_MIN_ROWS must be at least {MINIMUM_ROWS_FLOOR}')
    caution = positive_number('FRAUDOPS_DRIFT_PSI_THRESHOLD', os.getenv('FRAUDOPS_DRIFT_PSI_THRESHOLD', 0.10), float)
    action = positive_number('FRAUDOPS_DRIFT_PSI_ACTION', os.getenv('FRAUDOPS_DRIFT_PSI_ACTION', 0.25), float)
    if not caution < action:
        raise ValueError('FRAUDOPS_DRIFT_PSI_THRESHOLD must be below FRAUDOPS_DRIFT_PSI_ACTION')
    fixed = {key: os.environ[name] for key, name in (('baseline_start', 'FRAUDOPS_DRIFT_BASELINE_START'),
                                                     ('baseline_end', 'FRAUDOPS_DRIFT_BASELINE_END'))
             if os.getenv(name)}
    if os.getenv('FRAUDOPS_DRIFT_SCHEDULE') and len(fixed) != 2:
        # ML owner, 2026-12-21: scheduled runs compare against one fixed baseline, not the previous week.
        raise ValueError('A drift schedule needs FRAUDOPS_DRIFT_BASELINE_START and FRAUDOPS_DRIFT_BASELINE_END')
    sources = os.getenv('FRAUDOPS_LABEL_SOURCES')
    sources = json.loads(sources) if sources else []
    if not isinstance(sources, list) or not all(isinstance(item, str) and item for item in sources):
        raise ValueError('FRAUDOPS_LABEL_SOURCES must be a JSON list of label sources')
    return {'minimum_rows': minimum, 'run_purpose': purpose, 'label_sources': sources,
            'psi_caution': caution, 'psi_action': action,
            'minimum_recall_fraud': positive_number('FRAUDOPS_DRIFT_MIN_RECALL_FRAUD',
                                                    os.getenv('FRAUDOPS_DRIFT_MIN_RECALL_FRAUD', 200), int),
            'model_version': conf.get('model_version'), 'fixed_baseline': fixed}


def measure(conf, now, *, connect=None, policy_reader=None):
    """Read the windows once and return the aggregate report."""
    from fraudops_drift_report import build_report, query_rows, read_windows
    from fraudops_pipeline.rules.settings import database_connection
    from fraudops_retraining_policy import resolve_policy

    options = settings(conf)
    # A fixed baseline keeps slow drift visible; comparing week to week would hide it step by step.
    given = {'baseline_start', 'baseline_end'} & set(conf)
    windows = read_windows(conf if given else {**options['fixed_baseline'], **conf}, now)
    # The recall points follow the payment policy in force when the run starts (score_policies).
    policy = resolve_policy(reader=policy_reader)
    with (connect or database_connection)() as connection:
        rows = query_rows(connection, windows)
    return build_report(rows, windows, policy=policy, as_of=now, model_version=options['model_version'],
                        minimum_rows=options['minimum_rows'], psi_caution=options['psi_caution'],
                        psi_action=options['psi_action'],
                        label_sources=options['label_sources'],
                        minimum_recall_fraud=options['minimum_recall_fraud'], run_purpose=options['run_purpose'])


@dag(
    dag_id='fraudops_drift_monitor',
    start_date=datetime(2026, 12, 21, tzinfo=timezone.utc),
    # Off by default: a scheduled run on the small test DB would replace the reviewed integration result.
    schedule=os.getenv('FRAUDOPS_DRIFT_SCHEDULE') or None,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=timedelta(minutes=30),
    default_args={'on_failure_callback': notify_final_failure},
    tags=['fraudops', 'monitoring'],
)
def fraudops_drift_monitor():
    @task(retries=1, retry_delay=timedelta(minutes=1), execution_timeout=timedelta(minutes=10))
    def measure_distribution():
        context = get_current_context()
        dag_run = context['dag_run']
        conf = dag_run.conf or {}
        report = run_with_retry_policy('measure_distribution', measure, conf, datetime.now(timezone.utc))
        LOGGER.info('dag_run_id=%s model_version=%s baseline_rows=%s current_rows=%s distribution=%s recall=%s '
                    'score_policy=%s purpose=%s', dag_run.run_id, report['model_version'], report['baseline']['rows'],
                    report['current']['rows'],
                    [(d['field'], d['value'], d['state'], d['level']) for d in report['distribution']],
                    [r['state'] for r in report['recall_trend']], report['score_policy']['policy_version'],
                    report['run_purpose'])
        return report

    @task(execution_timeout=timedelta(minutes=5))
    def finalize_result(report):
        """Return the summary the backend reads; only aggregates, no transaction rows."""
        LOGGER.info('dag_run_id=%s final_result=%s', get_current_context()['dag_run'].run_id,
                    json.dumps(report, ensure_ascii=False, sort_keys=True))
        return report

    finalize_result(measure_distribution())


drift_dag = fraudops_drift_monitor()
