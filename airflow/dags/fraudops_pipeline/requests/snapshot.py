"""Runs on a snapshot that was prepared beforehand, and the part they share with administrator requests."""

import logging
import os
from pathlib import Path

from fraudops_pipeline.core.files import sha256, write_json
from fraudops_pipeline.data.snapshot import prepare_inputs, snapshot_paths, training_minimums
from fraudops_pipeline.modeling import registry
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.requests.run import Run
from fraudops_pipeline.rules.score_policy import current_policy, fix_run_policy, normalize_policy, policy_change
from fraudops_pipeline.rules.settings import model_artifacts, output_root

LOGGER = logging.getLogger(__name__)


def validate_conf(conf: dict) -> None:
    if type(conf.get('as_of_day')) is not int or conf['as_of_day'] < 0:
        raise ValueError('Trigger config requires a nonnegative integer as_of_day')
    if 'score_policy' in conf:
        normalize_policy(conf['score_policy'], 'input')


def snapshot_folder() -> Path:
    return Path(os.environ['FRAUDOPS_RETRAIN_SNAPSHOT'])


def run_policy(run: Run) -> dict:
    """The score policy of this run: decided at its first task, read back from the same file later."""
    return fix_run_policy(output_root() / 'run-policies' / f'{run.key}.json', run.conf.get('score_policy'))


def fetch(run: Run) -> dict:
    snapshot = snapshot_folder()
    policy = run_policy(run)
    LOGGER.info('dag_run_id=%s phase=fetch snapshot=%s score_policy=%s source=%s',
                run.run_id, snapshot, policy['policy_version'], policy['source'])
    return {'snapshot_path': str(snapshot), 'score_policy': policy}


def check(run: Run) -> dict:
    snapshot = snapshot_folder()
    summary, _ = prepare_inputs(snapshot, run.conf['as_of_day'], *training_minimums(snapshot))
    return log_check(run, {'should_train': summary['status'] == 'ready', 'counts': summary['counts'],
                           'reason': summary['status'], 'input_sha256': summary['input_sha256']})


def log_check(run: Run, checked: dict) -> dict:
    LOGGER.info('dag_run_id=%s phase=check counts=%s reason=%s', run.run_id, checked['counts'], checked['reason'])
    return checked


def train(run: Run, checked: dict) -> dict:
    snapshot, output, policy = start_training(run, checked)
    result = run_candidate(snapshot, output, run.conf['as_of_day'], candidate_model=run.conf.get('candidate_model'),
                           score_policy=policy)
    return training_response(run, snapshot, output, result, policy)


def start_training(run: Run, checked: dict) -> tuple[Path, Path, dict]:
    """Refuse a snapshot that changed after the check, and settle the folder and policy of this run."""
    snapshot = snapshot_folder()
    expected = checked.get('input_sha256')
    if expected is not None:
        files, _ = snapshot_paths(snapshot)
        if {name: sha256(path) for name, path in files.items()} != expected:
            raise ValueError('Prepared snapshot changed between validation and execution')
    output = output_root() / run.key
    policy = run_policy(run)
    LOGGER.info('dag_run_id=%s as_of_day=%s snapshot=%s output=%s score_policy=%s',
                run.run_id, run.conf['as_of_day'], snapshot, output, policy['policy_version'])
    return snapshot, output, policy


def training_response(run: Run, snapshot: Path, output: Path, result: dict, policy: dict) -> dict:
    """What finalize_result returns to the backend; registers the candidate first when the run asks for it."""
    registration = None
    if run.conf.get('register_challenger', False) and result.get('comparison', {}).get('approved'):
        registration = register_approved(run, snapshot, output, result, policy)
    response = {'status': result['status'], 'result_path': str(output / 'result.json'),
                'counts': result['counts'], 'score_policy': result.get('score_policy', policy)}
    if registration is not None:
        response['registration'] = registration
    if run.conf.get('candidate_model') == 'both' and 'comparison' in result:
        response['comparison'] = result['comparison']
    return response


def register_approved(run: Run, snapshot: Path, output: Path, result: dict, policy: dict) -> dict:
    """Register as challenger, unless the payment points changed since the comparison.

    An approval at other points says nothing about the policy that is in force now.
    """
    policy_now = current_policy(policy)
    change = policy_change(result.get('score_policy'), policy_now)
    if change is not None:
        LOGGER.warning('dag_run_id=%s registration blocked: compared at %s, current policy %s; '
                       'trigger a new run to compare again', run.run_id,
                       change['compared_policy_version'], change['current_policy_version'])
        return {'status': 'blocked_policy_changed', **change}
    registered = registry.register_challenger(snapshot, output, model_artifacts(), policy_now=policy_now)
    write_json(output / 'registry.json', registered)
    LOGGER.info('Registered challenger version=%s mlflow_run_id=%s',
                registered['model_version'], registered['mlflow_run_id'])
    return {'status': 'registered', 'model_version': registered['model_version'],
            'mlflow_run_id': registered['mlflow_run_id']}
