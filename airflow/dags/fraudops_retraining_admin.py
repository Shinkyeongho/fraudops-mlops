"""Handle administrator requests against an immutable prepared snapshot."""

import hashlib
import json
from pathlib import Path

from filelock import FileLock
import pandas as pd

from fraudops_retraining_candidate import load_labels, run_candidate, sha256, snapshot_paths
from fraudops_retraining_failures import failure_fields
from fraudops_retraining_policy import resolve_policy, same_contract


def normalize_request(payload):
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


def selected_transactions(snapshot, request, as_of_day):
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


def write_status(path, content):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def run_admin_request(snapshot, output_root, payload, as_of_day, *, run_id, candidate_model=None,
                      score_policy=None):
    if type(as_of_day) is not int or as_of_day < 0:
        raise ValueError('as_of_day must be a nonnegative integer')
    from fraudops_retraining_contract import validate_operating_candidate

    if candidate_model is not None:
        validate_operating_candidate(candidate_model)
    request = normalize_request(payload)
    paths, _ = snapshot_paths(snapshot)
    contract = {'request': request, 'as_of_day': as_of_day, 'candidate_model': candidate_model,
                'input_sha256': {name: sha256(path) for name, path in paths.items()}}
    key = hashlib.sha256(request['request_id'].encode()).hexdigest()[:24]
    directory = Path(output_root) / 'admin-requests' / key
    directory.mkdir(parents=True, exist_ok=True)
    status_path = directory / 'status.json'
    # A second run must retry instead of concurrently fitting the same request.
    with FileLock(str(directory / 'request.lock'), timeout=0):
        contract_path = directory / 'request.json'
        stored = json.loads(contract_path.read_text(encoding='utf-8')) if contract_path.exists() else None
        # The request keeps the policy of its first run; a retry in a later run compares at the same points.
        contract['score_policy'] = (stored['score_policy'] if stored and 'score_policy' in stored
                                    else score_policy or resolve_policy())
        if stored is not None and not same_contract(stored, contract):
            raise ValueError('request_id already exists with different inputs')
        if stored != contract:
            write_status(contract_path, contract)
        status = json.loads(status_path.read_text(encoding='utf-8')) if status_path.exists() else {}
        run_ids = list(dict.fromkeys([*status.get('dag_run_ids', []), run_id]))
        if status.get('state') in ('completed', 'skipped'):
            status['dag_run_ids'] = run_ids
            write_status(status_path, status)
            return status
        status = {'request_id': request['request_id'], 'dag_run_ids': run_ids, 'state': 'running',
                  'status_path': str(status_path)}
        write_status(status_path, status)
        try:
            selection = selected_transactions(snapshot, request, as_of_day)
            status['selection'] = selection
            if not selection['included_count']:
                status.update(state='skipped', reason='no_eligible_selected_transactions')
            else:
                candidate = directory / 'candidate'
                result = run_candidate(snapshot, candidate, as_of_day, candidate_model=candidate_model,
                                       score_policy=contract['score_policy'])
                skipped = result['status'].startswith('skipped_')
                status.update(state='skipped' if skipped else 'completed', reason=result['status'],
                              result_path=str(candidate / 'result.json'), counts=result['counts'],
                              comparison=result.get('comparison'))
            write_status(status_path, status)
            return status
        except BaseException as error:  # AirflowTaskTimeout derives from BaseException; the status must not stay running
            status.update(state='failed', **failure_fields(error, 'admin_request'))
            write_status(status_path, status)
            raise
