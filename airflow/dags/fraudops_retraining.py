"""Retraining: fetch the transactions of a request, check them, then train and compare or skip.

    fetch_transactions >> check_data >> choose_training_path >> train_candidate or skip_training
                                                             >> finalize_result

The backend reads the return value of finalize_result. This file holds the order of the tasks, their
time limits and their retries; the work is in fraudops_pipeline/requests.
"""

from datetime import datetime, timedelta, timezone
import logging
import os

from airflow.sdk import dag, get_current_context, task
from fraudops_pipeline.monitoring.alerts import notify_final_failure, notify_run_failure, run_with_retry_policy
from fraudops_pipeline.requests.run import Run

LOGGER = logging.getLogger(__name__)


def minutes(name, default):
    """Read a positive time limit in minutes from the environment."""
    value = int(os.getenv(name, default))
    if value < 1:
        raise ValueError(f'{name} must be a positive number of minutes')
    return timedelta(minutes=value)


# Time limits, because one stuck run would hold the queue (max_active_runs=1).
# Training took about 8 minutes on the full 58,731-row evaluation snapshot (two-candidate run, 12-16).
QUERY_TIMEOUT = minutes('FRAUDOPS_QUERY_TIMEOUT_MINUTES', 10)
CHECK_TIMEOUT = minutes('FRAUDOPS_CHECK_TIMEOUT_MINUTES', 15)
TRAIN_TIMEOUT = minutes('FRAUDOPS_TRAIN_TIMEOUT_MINUTES', 60)
RESULT_TIMEOUT = minutes('FRAUDOPS_RESULT_TIMEOUT_MINUTES', 5)
RETRY = {'retries': 1, 'retry_delay': timedelta(minutes=1)}
# Longest path when every attempt runs to its limit: fetch, check and train twice each with a retry
# delay, then finalize = 2*10+1 + 2*15+1 + 2*60+1 + 5 = 178 minutes. The run limit stays above it so a
# stuck task fails (and alerts) at task level first; dagrun_timeout is only the safety net.
RUN_TIMEOUT = minutes('FRAUDOPS_RUN_TIMEOUT_MINUTES', 180)


def current_run():
    dag_run = get_current_context()['dag_run']
    return Run(dag_run.run_id, dag_run.conf or {})


@dag(
    dag_id='fraudops_retraining',
    start_date=datetime(2026, 12, 11, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    dagrun_timeout=RUN_TIMEOUT,
    # Called for a task only after its last retry fails; the alert never changes the failed state.
    default_args={'on_failure_callback': notify_final_failure},
    # A run stopped by dagrun_timeout skips its running task, so only the DAG callback reports it.
    on_failure_callback=notify_run_failure,
    tags=['fraudops', 'retraining'],
)
def fraudops_retraining():
    # What a task does depends on the request in the DAG conf; fraudops_pipeline/requests/kinds.py decides.
    # It is imported inside the tasks because the scheduler parses this file again and again, and pandas
    # and scikit-learn would be loaded each time.
    @task(**RETRY, execution_timeout=QUERY_TIMEOUT)
    def fetch_transactions():
        from fraudops_pipeline.requests import kinds

        return run_with_retry_policy('fetch_transactions', kinds.fetch, current_run())

    @task(**RETRY, execution_timeout=CHECK_TIMEOUT)
    def check_data():
        from fraudops_pipeline.requests import kinds

        return run_with_retry_policy('check_data', kinds.check, current_run())

    @task.branch
    def choose_training_path(check):
        target = 'train_candidate' if check['should_train'] else 'skip_training'
        LOGGER.info('dag_run_id=%s selected_task=%s', current_run().run_id, target)
        return target

    @task(**RETRY, execution_timeout=TRAIN_TIMEOUT)
    def train_candidate(check):
        from fraudops_pipeline.requests import kinds

        return run_with_retry_policy('train_candidate', kinds.train, current_run(), check)

    @task(execution_timeout=CHECK_TIMEOUT)
    def skip_training(check):
        from fraudops_pipeline.requests import kinds

        return kinds.skip(current_run(), check)

    @task(trigger_rule='none_failed_min_one_success', execution_timeout=RESULT_TIMEOUT)
    def finalize_result():
        context = get_current_context()
        results = context['ti'].xcom_pull(task_ids=['train_candidate', 'skip_training'])
        result = next((item for item in results if item is not None), None)
        if result is None:
            raise ValueError('No training or skip result was produced')
        LOGGER.info('dag_run_id=%s final_result=%s', context['dag_run'].run_id, result)
        return result

    fetched = fetch_transactions()
    checked = check_data()
    fetched >> checked
    choice = choose_training_path(checked)
    trained = train_candidate(checked)
    skipped = skip_training(checked)
    choice >> [trained, skipped]
    [trained, skipped] >> finalize_result()


retraining_dag = fraudops_retraining()
