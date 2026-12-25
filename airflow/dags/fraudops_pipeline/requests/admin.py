"""Administrator requests against a snapshot that was prepared beforehand."""

from pathlib import Path

import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.data.request_store import RequestFolder
from fraudops_pipeline.data.snapshot import load_labels, snapshot_paths
from fraudops_pipeline.modeling.candidate import run_candidate
from fraudops_pipeline.requests import snapshot as snapshot_run
from fraudops_pipeline.requests.run import Run
from fraudops_pipeline.rules.model_contract import validate_operating_candidate
from fraudops_pipeline.rules.score_policy import resolve_policy
from fraudops_pipeline.rules.settings import output_root

NOTHING_SELECTED = 'no_eligible_selected_transactions'


def normalize_request(payload: dict) -> dict:
    fields = {'request_id', 'transaction_ids', 'id_namespace'}
    if not isinstance(payload, dict) or set(payload) != fields:
        raise ValueError(f'admin_request requires exactly {sorted(fields)}')
    request_id = payload['request_id']
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        raise ValueError('request_id must be a nonempty string up to 128 characters')
    if payload['id_namespace'] != 'snapshot_transaction_id':
        raise ValueError('Map service IDs to snapshot_transaction_id before calling this adapter')
    ids = payload['transaction_ids']
    if not isinstance(ids, list) or not ids:
        raise ValueError('transaction_ids must be a nonempty list')
    if any(type(value) not in (str, int) or not str(value).strip() for value in ids):
        raise ValueError('Transaction IDs must be nonempty strings or integers')
    # Preserve string identifiers, including leading zeroes; count each ID once.
    normalized = sorted(set(str(value) for value in ids))
    return {'request_id': request_id, 'transaction_ids': normalized,
            'id_namespace': payload['id_namespace']}


def selected_transactions(snapshot: Path, request: dict, as_of_day: int) -> dict:
    """Which of the selected transactions are in the training period with a usable label, and why not."""
    paths, ext = snapshot_paths(snapshot)
    train_path = paths[f'train.{ext}']
    ready = load_labels(train_path, as_of_day, require_new=True)
    train = (pd.read_parquet(train_path) if ext == 'parquet' else
             pd.read_csv(train_path, dtype={'TransactionID': 'string'}))
    train.TransactionID = train.TransactionID.astype('string')
    train = train.set_index('TransactionID', verify_integrity=True)
    ready_ids = set(ready.TransactionID)
    held_out = set()
    for split in ('calibration', 'validation'):
        path = snapshot / f'{split}.{ext}'
        if path.exists():
            rows = pd.read_parquet(path, columns=['TransactionID']) if ext == 'parquet' else pd.read_csv(
                path, usecols=['TransactionID'], dtype={'TransactionID': 'string'})
            held_out.update(rows.TransactionID.astype('string'))
    included, excluded = [], []
    for transaction_id in request['transaction_ids']:
        if transaction_id in held_out:
            reason = 'held_out_transaction'
        elif transaction_id not in train.index:
            reason = 'not_in_prepared_training_snapshot'
        elif transaction_id in ready_ids:
            included.append(transaction_id)
            continue
        elif train.loc[transaction_id, 'label_status'] != 'confirmed':
            reason = 'label_pending'
        else:
            reason = 'label_after_cutoff'
        excluded.append({'transaction_id': transaction_id, 'reason': reason})
    return {'selected_count': len(request['transaction_ids']), 'included_count': len(included),
            'included_ids': included, 'excluded': excluded}


def run_admin_request(snapshot: Path, root: Path, payload: dict, as_of_day: int, *, run_id: str,
                      candidate_model: str | None = None, score_policy: dict | None = None) -> dict:
    if type(as_of_day) is not int or as_of_day < 0:
        raise ValueError('as_of_day must be a nonnegative integer')
    if candidate_model is not None:
        validate_operating_candidate(candidate_model)
    request = normalize_request(payload)
    paths, _ = snapshot_paths(snapshot)
    contract = {'request': request, 'as_of_day': as_of_day, 'candidate_model': candidate_model,
                'input_sha256': {name: sha256(path) for name, path in paths.items()}}
    folder = RequestFolder(root, 'admin_request', request['request_id'])
    with folder.lock():
        # The request keeps the policy of its first run; a retry in a later run compares at the same points.
        stored = folder.stored_contract() or {}
        contract['score_policy'] = stored.get('score_policy') or score_policy or resolve_policy()
        folder.keep_contract(contract)
        finished = folder.finished_status(run_id)
        if finished is not None:
            return finished
        with folder.running(run_id, failed_phase='admin_request') as status:
            status['selection'] = selected_transactions(snapshot, request, as_of_day)
            if not status['selection']['included_count']:
                status.update(state='skipped', reason=NOTHING_SELECTED)
                return status
            candidate = folder.path / 'candidate'
            result = run_candidate(snapshot, candidate, as_of_day, candidate_model=candidate_model,
                                   score_policy=contract['score_policy'])
            status.update(state='skipped' if result['status'].startswith('skipped_') else 'completed',
                          reason=result['status'], result_path=str(candidate / 'result.json'),
                          counts=result['counts'], comparison=result.get('comparison'))
            return status


def check(run: Run) -> dict:
    """Stop before the snapshot check when none of the selected transactions may be used."""
    selection = selected_transactions(snapshot_run.snapshot_folder(), normalize_request(run.conf['admin_request']),
                                      run.conf['as_of_day'])
    if not selection['included_count']:
        return snapshot_run.log_check(run, {'should_train': False, 'counts': {}, 'reason': NOTHING_SELECTED})
    return snapshot_run.check(run)


def train(run: Run, checked: dict) -> dict:
    snapshot, _, policy = snapshot_run.start_training(run, checked)
    status = run_admin_request(snapshot, output_root(), run.conf['admin_request'], run.conf['as_of_day'],
                               run_id=run.run_id, candidate_model=run.conf.get('candidate_model'),
                               score_policy=policy)
    if 'result_path' not in status:
        return status
    output = Path(status['result_path']).parent
    response = snapshot_run.training_response(run, snapshot, output, read_json(output / 'result.json'), policy)
    return {**response, **{name: status[name] for name in ('request_id', 'status_path', 'state', 'selection')}}
