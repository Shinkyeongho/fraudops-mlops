"""Operational drift monitor: amount, score and payment-band PSI per serving model, recall once labels exist.

The backend reads the return value of finalize_result (GET /admin/monitoring/drift); see
docs/drift-monitoring-handoff.md. DAG conf and environment variables are listed in
fraudops_pipeline/monitoring/drift_run.py.
"""

from datetime import datetime, timedelta, timezone
import json
import logging
import os

from airflow.sdk import dag, get_current_context, task
from fraudops_pipeline.monitoring.alerts import notify_final_failure, run_with_retry_policy

LOGGER = logging.getLogger(__name__)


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
        # Imported in the task: the scheduler parses this file often and does not need pandas for that.
        from fraudops_pipeline.monitoring.drift_run import measure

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
        from fraudops_pipeline.monitoring.drift_notice import notify_action_level

        run_id = get_current_context()['dag_run'].run_id
        LOGGER.info('dag_run_id=%s final_result=%s', run_id, json.dumps(report, ensure_ascii=False, sort_keys=True))
        notify_action_level(report, run_id)
        return report

    finalize_result(measure_distribution())


drift_dag = fraudops_drift_monitor()
