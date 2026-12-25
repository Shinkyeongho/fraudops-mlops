"""Service requests: an administrator selects service transactions, the run reads MySQL itself.

One request goes through three DAG tasks (fetch, assess, execute). Each task calls run_service_request
again; what an earlier task or an earlier run already finished is read back from the request folder.
"""

from collections.abc import Callable
from io import StringIO
import json
import logging
import os
from pathlib import Path

import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256, write_json
from fraudops_pipeline.core.times import utc
from fraudops_pipeline.data.request_store import RequestFolder
from fraudops_pipeline.data.service_rows import assess_rows, prepare_service_snapshot, query_service_rows
from fraudops_pipeline.data.snapshot import training_shortages
from fraudops_pipeline.modeling.comparison_store import train_or_reuse
from fraudops_pipeline.modeling.reference import score_registered_reference
from fraudops_pipeline.requests.run import Run
from fraudops_pipeline.rules import settings as project
from fraudops_pipeline.rules.model_contract import validate_operating_candidate
from fraudops_pipeline.rules.score_policy import resolve_policy
from fraudops_pipeline.rules.service_request import settings_from_env, validate_request
from fraudops_pipeline.rules.team_ml import team_minimums, use_ml_source

LOGGER = logging.getLogger(__name__)
# 'complete' does all three phases in one call, for the command line.
PHASES = ('fetch', 'assess', 'execute', 'complete')


def validate_conf(conf: dict) -> None:
    if conf.get('register_challenger', False):
        raise ValueError('Service requests return comparison results for backend review')
    if 'score_policy' in conf:
        raise ValueError('Service requests read the score policy from the database')


def fetch(run: Run) -> dict:
    return run_phase(run, 'fetch')


def check(run: Run) -> dict:
    status = run_phase(run, 'assess')
    return {'should_train': status['state'] == 'running', 'response': status}


def train(run: Run, checked: dict) -> dict:
    return run_phase(run, 'execute')


def skip(run: Run, checked: dict) -> dict:
    """The check already stored the finished status with its reason."""
    return checked['response']


def run_phase(run: Run, phase: str) -> dict:
    status = run_service_request(run.conf['service_request'], project.output_root(), run_id=run.run_id,
                                 candidate_model=run.conf.get('candidate_model'), phase=phase)
    LOGGER.info('dag_run_id=%s phase=%s state=%s counts=%s reason=%s',
                run.run_id, phase, status['state'], status.get('counts'), status.get('reason'))
    return status


def run_service_request(payload: dict, root: Path, *, run_id: str, candidate_model: str | None = 'lightgbm',
                        settings: dict | None = None, row_loader: Callable | None = None, phase: str = 'complete',
                        policy_reader: Callable | None = None) -> dict:
    """Bring the request up to the given phase and return its status."""
    if phase not in PHASES:
        raise ValueError('Unknown service request phase')
    settings = settings or settings_from_env()
    request, _ = validate_request(payload, settings)
    candidate_model = candidate_model or 'lightgbm'
    if candidate_model != 'both':
        validate_operating_candidate(candidate_model)
    use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])

    folder = RequestFolder(root, 'service_request', request['request_id'])
    # May ask the Registry and the database, so it runs before the lock is taken.
    contract = request_contract(request, settings, candidate_model, folder.stored_contract(), policy_reader)
    with folder.lock():
        folder.keep_contract(contract)
        finished = folder.finished_status(run_id)
        if finished is not None:
            return finished
        source_rows = folder.path / 'source-rows.json'
        if source_rows.exists():
            evidence_source = folder.status().get('evidence_source')
        else:
            evidence_source = 'injected_fixture' if row_loader else 'mysql'
        with folder.running(run_id, failed_phase=phase, evidence_source=evidence_source, phase=phase) as status:
            rows = load_rows(source_rows, row_loader or query_service_rows, contract)
            if phase == 'fetch':
                status.update(phase='queried', source_sha256=sha256(source_rows))
                return status
            selection, counts, eligible, records = assess_rows(rows, request, settings)
            min_new_labels, min_train_fraud = team_minimums()
            missing = training_shortages(counts, min_new_labels, min_train_fraud)
            status.update(selection=selection, counts=counts,
                          required={'new_confirmed': min_new_labels, 'train_fraud': min_train_fraud},
                          missing=missing, source_sha256=sha256(source_rows))
            if any(missing.values()):
                status.update(state='skipped', reason='skipped_insufficient_labels')
            elif not selection['included_transaction_ids']:
                status.update(state='skipped', reason='no_eligible_selected_transactions')
            elif phase == 'assess':
                status.update(phase='validated')
            else:
                snapshot = folder.path / 'snapshot'
                as_of_day = prepare_comparison(snapshot, eligible, records, contract, sha256(source_rows))
                status.update(compare_candidate(snapshot, root, as_of_day, contract, counts, evidence_source))
            return status


def request_contract(request: dict, settings: dict, candidate_model: str, stored: dict | None,
                     policy_reader: Callable | None) -> dict:
    """Everything that decides the outcome of the request. Written once and compared on every later run.

    The reference version and the score policy are looked up by the first run only. Later phases and
    retries take the stored answers, so a promotion or a policy change in between does not mix two
    settings in one request.
    """
    stored = stored or {}
    schema_path = os.getenv('FRAUDOPS_INPUT_SCHEMA')
    return {'request': request, 'settings': settings, 'candidate_model': candidate_model,
            'reference_version': resolve_reference_version(os.getenv('FRAUDOPS_REFERENCE_VERSION'), stored),
            'input_schema_sha256': sha256(Path(schema_path)) if schema_path else None,
            'score_policy': stored.get('score_policy') or resolve_policy(reader=policy_reader)}


def resolve_reference_version(configured: str | None, stored: dict | None = None) -> str | None:
    """Choose the serving model that candidates are compared with.

    A number pins that version. 'champion' asks the Registry, so that the reference follows a promotion;
    the answer is kept in the request's contract, which stored carries on later runs.
    """
    if configured is None or (configured.isascii() and configured.isdecimal()):
        return configured
    if configured != 'champion':
        raise ValueError("FRAUDOPS_REFERENCE_VERSION must be a model number or 'champion'")
    if stored:
        return stored['reference_version']
    import mlflow
    from config import REGISTERED_MODEL_NAME

    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    return str(mlflow.MlflowClient().get_model_version_by_alias(REGISTERED_MODEL_NAME, 'champion').version)


def load_rows(source_rows: Path, load: Callable, contract: dict) -> pd.DataFrame:
    """Query once per request. Labels that arrive later would change the data between check and training."""
    if source_rows.exists():
        return pd.read_json(StringIO(source_rows.read_text(encoding='utf-8')), orient='table')
    rows = load(contract['settings'], contract['request']['selected_transaction_ids'])
    write_json(source_rows, json.loads(rows.to_json(orient='table', date_format='iso', index=False)))
    return rows


def prepare_comparison(snapshot: Path, eligible: pd.DataFrame, records: pd.Series, contract: dict,
                       source_hash: str) -> int:
    """Build the snapshot and the reference scores that are missing; return the snapshot's as-of day."""
    if snapshot.exists():
        as_of_day = read_json(snapshot / 'snapshot_audit.json')['as_of_day']
    else:
        as_of_day = prepare_service_snapshot(eligible, records, contract['settings'], contract['request'], snapshot,
                                             source_hash)
    reference_files = (snapshot / 'reference.json', snapshot / 'reference_scores.csv')
    if not all(path.exists() for path in reference_files):
        # One file without the other is left from an interrupted run; no candidate has used it yet.
        for path in reference_files:
            path.unlink(missing_ok=True)
        score_registered_reference(snapshot, as_of_day, contract['reference_version'], project.model_artifacts(),
                                   model_uri=os.getenv('FRAUDOPS_REFERENCE_MODEL_URI'))
    return as_of_day


def compare_candidate(snapshot: Path, root: Path, as_of_day: int, contract: dict, counts: dict,
                      evidence_source: str) -> dict:
    """Train, or reuse a finished comparison with the same inputs; return the fields for the status."""
    result, result_path, comparison_key, reused = train_or_reuse(
        snapshot, root, as_of_day, contract['candidate_model'], contract['reference_version'], counts,
        contract['score_policy'])
    settings = contract['settings']
    return {'state': 'skipped' if result['status'].startswith('skipped_') else 'completed',
            'reason': result['status'], 'comparison': result.get('comparison'),
            'result_path': str(result_path), 'comparison_key': comparison_key, 'reused_comparison': reused,
            'comparison_context': {
                'evaluation_start': utc(settings['calibration_end']).isoformat(),
                'evaluation_end': utc(settings['evaluation_end']).isoformat(),
                'data_source': evidence_source,
                'reference_version': contract['reference_version'],
                'score_policy': contract['score_policy'],
            }}
