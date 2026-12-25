"""Query, validate, branch and train from an immutable retraining request."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path

from airflow.sdk import dag, get_current_context, task
from fraudops_retraining_candidate import prepare_inputs, run_candidate, sha256, snapshot_paths
from fraudops_retraining_failures import notify_final_failure, notify_run_failure, run_with_retry_policy
from fraudops_retraining_policy import current_policy, fix_run_policy, normalize_policy, policy_change

LOGGER = logging.getLogger(__name__)


def minutes(name, default):
    """Read a positive time limit in minutes from the environment."""
    value = int(os.getenv(name, default))
    if value < 1:
        raise ValueError(f'{name} must be a positive number of minutes')
    return timedelta(minutes=value)


# Time limits (feedback 12-21 item 8). One stuck run must not hold the queue (max_active_runs=1).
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


def validate_conf(conf):
    if 'service_request' in conf and 'admin_request' in conf:
        raise ValueError('Choose service_request or admin_request')
    register = conf.get('register_challenger', False)
    if type(register) is not bool:
        raise ValueError('register_challenger must be a boolean')
    if conf.get('candidate_model') == 'both' and (register or 'admin_request' in conf):
        raise ValueError('Use two-candidate mode for comparison without automatic registration')
    if 'service_request' in conf:
        if register:
            raise ValueError('Service requests return comparison results for backend review')
        if 'score_policy' in conf:
            raise ValueError('Service requests read the score policy from the database')
    elif type(conf.get('as_of_day')) is not int or conf['as_of_day'] < 0:
        raise ValueError('Trigger config requires a nonnegative integer as_of_day')
    if 'score_policy' in conf:
        normalize_policy(conf['score_policy'], 'input')


def run_key(dag_run):
    return hashlib.sha256(dag_run.run_id.encode()).hexdigest()[:24]


def run_policy(dag_run):
    """The score policy of a snapshot run: read at its first task, then read back from the same file."""
    conf = dag_run.conf or {}
    path = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']) / 'run-policies' / f'{run_key(dag_run)}.json'
    return fix_run_policy(path, conf.get('score_policy'))


def service_phase(dag_run, phase):
    from fraudops_retraining_history import history_enabled, run_with_history
    from fraudops_retraining_service import run_service_request, settings_from_env

    conf = dag_run.conf or {}
    call = {'run_id': dag_run.run_id, 'candidate_model': conf.get('candidate_model'), 'phase': phase}
    output = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT'])
    if history_enabled():
        result = run_with_history(conf['service_request'], output, runner=run_service_request,
                                  settings=settings_from_env(), **call)
    else:
        result = run_service_request(conf['service_request'], output, **call)
    LOGGER.info('dag_run_id=%s phase=%s state=%s counts=%s reason=%s',
                dag_run.run_id, phase, result['state'], result.get('counts'), result.get('reason'))
    return result


def snapshot_check(conf):
    snapshot = Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])
    if 'admin_request' in conf:
        from fraudops_retraining_admin import normalize_request, selected_transactions

        selection = selected_transactions(snapshot, normalize_request(conf['admin_request']), conf['as_of_day'])
        if not selection['included_count']:
            return {'should_train': False, 'counts': {}, 'reason': 'no_eligible_selected_transactions'}
    minimum_labels, minimum_fraud = 10000, 300
    audit_path = snapshot / 'snapshot_audit.json'
    team_gold = audit_path.exists() and json.loads(audit_path.read_text(encoding='utf-8-sig')).get('profile') == 'team_gold'
    if team_gold and os.getenv('FRAUDOPS_ML_SOURCE'):
        from fraudops_retraining_team import use_ml_source

        use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
        from config import RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
        minimum_labels, minimum_fraud = RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
    summary, _ = prepare_inputs(snapshot, conf['as_of_day'], minimum_labels, minimum_fraud)
    return {'should_train': summary['status'] == 'ready', 'counts': summary['counts'],
            'reason': summary['status'], 'input_sha256': summary['input_sha256']}


def execute_snapshot_request(dag_run, expected_inputs=None):
    """Keep existing snapshot outputs, registration and retry identities."""
    conf = dag_run.conf or {}
    as_of_day = conf['as_of_day']
    snapshot = Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])
    if expected_inputs is not None:
        files, _ = snapshot_paths(snapshot)
        if {name: sha256(path) for name, path in files.items()} != expected_inputs:
            raise ValueError('Prepared snapshot changed between validation and execution')
    output = Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']) / run_key(dag_run)
    policy = run_policy(dag_run)
    LOGGER.info('dag_run_id=%s as_of_day=%s snapshot=%s output=%s score_policy=%s',
                dag_run.run_id, as_of_day, snapshot, output, policy['policy_version'])
    if 'admin_request' in conf:
        from fraudops_retraining_admin import run_admin_request

        admin_status = run_admin_request(
            snapshot, Path(os.environ['FRAUDOPS_RETRAIN_OUTPUT']), conf['admin_request'],
            as_of_day, run_id=dag_run.run_id, candidate_model=conf.get('candidate_model'), score_policy=policy,
        )
        if 'result_path' not in admin_status:
            return admin_status
        output = Path(admin_status['result_path']).parent
        result = json.loads((output / 'result.json').read_text(encoding='utf-8'))
    else:
        result = run_candidate(snapshot, output, as_of_day, candidate_model=conf.get('candidate_model'),
                               score_policy=policy)
    registration = None
    if conf.get('register_challenger', False) and result.get('comparison', {}).get('approved'):
        from fraudops_retraining_registry import register_challenger

        # Request item 5: a comparison made at other points is not approval evidence for the current policy.
        policy_now = current_policy(policy)
        change = policy_change(result.get('score_policy'), policy_now)
        if change is not None:
            registration = {'status': 'blocked_policy_changed', **change}
            LOGGER.warning('dag_run_id=%s registration blocked: compared at %s, current policy %s; '
                           'trigger a new run to compare again', dag_run.run_id,
                           change['compared_policy_version'], change['current_policy_version'])
        else:
            registered = register_challenger(snapshot, output, Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS']),
                                             policy_now=policy_now)
            temporary = output / '.registry.json.tmp'
            temporary.write_text(json.dumps(registered, indent=2), encoding='utf-8')
            temporary.replace(output / 'registry.json')
            LOGGER.info('Registered challenger version=%s mlflow_run_id=%s',
                        registered['model_version'], registered['mlflow_run_id'])
            registration = {'status': 'registered', 'model_version': registered['model_version'],
                            'mlflow_run_id': registered['mlflow_run_id']}
    response = {'status': result['status'], 'result_path': str(output / 'result.json'),
                'counts': result['counts'], 'score_policy': result.get('score_policy', policy)}
    if registration is not None:
        response['registration'] = registration
    if conf.get('candidate_model') == 'both' and 'comparison' in result:
        response['comparison'] = result['comparison']
    if 'admin_request' in conf:
        response.update(request_id=admin_status['request_id'], status_path=admin_status['status_path'],
                        state=admin_status['state'], selection=admin_status['selection'])
    return response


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
    @task(**RETRY, execution_timeout=QUERY_TIMEOUT)
    def fetch_transactions():
        return run_with_retry_policy('fetch_transactions', _fetch_transactions)

    def _fetch_transactions():
        dag_run = get_current_context()['dag_run']
        conf = dag_run.conf or {}
        validate_conf(conf)
        if 'service_request' in conf:
            return service_phase(dag_run, 'fetch')
        snapshot = Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])
        # Fix the score policy when the run starts (request item 1); later tasks read the same file.
        policy = run_policy(dag_run)
        LOGGER.info('dag_run_id=%s phase=fetch snapshot=%s score_policy=%s source=%s',
                    dag_run.run_id, snapshot, policy['policy_version'], policy['source'])
        return {'snapshot_path': str(snapshot), 'score_policy': policy}

    @task(**RETRY, execution_timeout=CHECK_TIMEOUT)
    def check_data():
        return run_with_retry_policy('check_data', _check_data)

    def _check_data():
        dag_run = get_current_context()['dag_run']
        conf = dag_run.conf or {}
        if 'service_request' in conf:
            result = service_phase(dag_run, 'assess')
            return {'should_train': result['state'] == 'running', 'response': result}
        result = snapshot_check(conf)
        LOGGER.info('dag_run_id=%s phase=check counts=%s reason=%s',
                    dag_run.run_id, result['counts'], result['reason'])
        return result

    @task.branch
    def choose_training_path(check):
        target = 'train_candidate' if check['should_train'] else 'skip_training'
        LOGGER.info('dag_run_id=%s selected_task=%s', get_current_context()['dag_run'].run_id, target)
        return target

    @task(**RETRY, execution_timeout=TRAIN_TIMEOUT)
    def train_candidate(check):
        return run_with_retry_policy('train_candidate', _train_candidate, check)

    def _train_candidate(check):
        dag_run = get_current_context()['dag_run']
        if 'service_request' in (dag_run.conf or {}):
            return service_phase(dag_run, 'execute')
        return execute_snapshot_request(dag_run, check.get('input_sha256'))

    @task(execution_timeout=CHECK_TIMEOUT)
    def skip_training(check):
        dag_run = get_current_context()['dag_run']
        if 'service_request' in (dag_run.conf or {}):
            return check['response']
        # The existing runner writes the same skip result without fitting a model.
        return execute_snapshot_request(dag_run, check.get('input_sha256'))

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
