"""Read-only service-transaction adapter for administrator retraining requests."""

from io import StringIO
import hashlib
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from filelock import FileLock
import pandas as pd

from fraudops_retraining_admin import write_status
from fraudops_retraining_failures import failure_fields
from fraudops_retraining_candidate import run_candidate, sha256, snapshot_paths, training_shortages
from fraudops_retraining_policy import resolve_policy, same_contract
from fraudops_retraining_team import use_ml_source


def utc(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError('Provide a timestamp with an explicit UTC offset')
    return stamp.tz_convert('UTC')


def settings_from_env():
    return {'train_start': os.environ['FRAUDOPS_TRAIN_START'],
            'train_end': os.environ['FRAUDOPS_TRAIN_END'],
            'calibration_end': os.environ['FRAUDOPS_CALIBRATION_END'],
            'evaluation_end': os.environ['FRAUDOPS_EVALUATION_END'],
            'new_after': os.environ['FRAUDOPS_NEW_LABELS_AFTER'],
            'label_sources': json.loads(os.environ['FRAUDOPS_LABEL_SOURCES'])}


def validate_request(payload, settings):
    expected = {'request_id', 'selected_transaction_ids', 'reason', 'as_of_time'}
    if not isinstance(payload, dict) or set(payload) != expected:
        raise ValueError(f'service_request requires exactly {sorted(expected)}')
    if not isinstance(payload['request_id'], str) or not payload['request_id'].strip() or len(payload['request_id']) > 128:
        raise ValueError('request_id must be a nonempty string of at most 128 characters')
    ids = payload['selected_transaction_ids']
    if not isinstance(ids, list) or not ids or any(type(i) is not int or i <= 0 for i in ids):
        raise ValueError('selected_transaction_ids must contain positive integer service IDs')
    if not isinstance(payload['reason'], str) or not payload['reason'].strip():
        raise ValueError('reason must be a nonempty string')
    times = {k: utc(settings[k]) for k in ('train_start','train_end','calibration_end','evaluation_end','new_after')}
    cutoff = utc(payload['as_of_time'])
    if not (times['train_start'] < times['train_end'] < times['calibration_end'] < times['evaluation_end'] <= cutoff):
        raise ValueError('Require ordered non-overlapping split boundaries no later than as_of_time')
    if times['new_after'] > cutoff:
        raise ValueError('new_after must not be later than as_of_time')
    if any(t != t.normalize() for k,t in times.items() if k != 'new_after'):
        raise ValueError('Split boundaries must be UTC midnight; intervals are left-closed, right-open')
    sources = settings['label_sources']
    if not isinstance(sources,list) or not sources or any(not isinstance(s,str) or not s for s in sources):
        raise ValueError('label_sources must be a nonempty explicit allowlist')
    request = {**payload, 'selected_transaction_ids': sorted(set(ids)), 'as_of_time': cutoff.isoformat()}
    return request, times


def query_service_rows(settings, ids):
    import pymysql

    connection = pymysql.connect(host=os.environ['FRAUDOPS_DB_HOST'],
        port=int(os.getenv('FRAUDOPS_DB_PORT','3306')), user=os.environ['FRAUDOPS_DB_USER'],
        password=os.environ['FRAUDOPS_DB_PASSWORD'], database=os.getenv('FRAUDOPS_DB_NAME','fraudops'),
        charset='utf8mb4', connect_timeout=10, read_timeout=60)
    with connection:
        with connection.cursor() as cursor:
            cursor.execute("SET SESSION time_zone = '+00:00'")
            # Read selected rows outside the training range too, so exclusion is explicit.
            placeholders = ','.join(['%s'] * len(ids))
            cursor.execute(f'''SELECT t.transaction_id, t.source_dataset, t.source_transaction_id,
                t.amount, t.model_features, t.created_at,
                l.is_fraud, l.label_source, l.labeled_at
                FROM transactions t LEFT JOIN fraud_labels l ON l.transaction_id=t.transaction_id
                WHERE (t.created_at >= %s AND t.created_at < %s)
                   OR t.transaction_id IN ({placeholders})
                ORDER BY t.created_at,t.transaction_id''',
                (utc(settings['train_start']).tz_localize(None).to_pydatetime(),
                 utc(settings['evaluation_end']).tz_localize(None).to_pydatetime(), *ids))
            return pd.DataFrame(cursor.fetchall(),columns=[c[0] for c in cursor.description])


def input_record(row):
    try:
        record = json.loads(row.model_features) if isinstance(row.model_features,str) else row.model_features
        if not isinstance(record,dict) or any(k in record for k in ('isFraud','is_fraud','label_status','labeled_at')):
            return None
        amount = float(row.amount)
        values = [amount, float(record['TransactionDT']), float(record['card1'])]
        if not all(math.isfinite(v) for v in values) or amount < 0:
            return None
        if 'TransactionAmt' in record and not math.isclose(float(record['TransactionAmt']),amount,rel_tol=1e-7,abs_tol=1e-6):
            return None
        return {**record, 'TransactionAmt': amount}
    except (KeyError,ValueError,TypeError,OverflowError):
        return None


def newly_usable(created, labeled, settings):
    """Labels the last completed run did not train on.

    A transaction can be labelled before the last run and still be new: it sat in that run's selection or
    evaluation split and only now enters the training split. The label time alone would miss it.
    """
    fresh = labeled.gt(utc(settings['new_after']))
    if settings.get('previous_train_end'):
        fresh |= created.ge(utc(settings['previous_train_end']))
    return fresh


def assess_rows(rows, request, settings):
    _, times = validate_request(request,settings)
    rows = rows.copy()
    if rows.transaction_id.isna().any() or rows.transaction_id.duplicated().any():
        raise ValueError('DB rows require unique service transaction IDs')
    created = pd.to_datetime(rows.created_at,utc=True)
    labeled = pd.to_datetime(rows.labeled_at,utc=True)
    reasons = pd.Series('',index=rows.index)
    def exclude(mask, reason):
        reasons.loc[mask & reasons.eq('')] = reason
    exclude(rows.is_fraud.isna() | labeled.isna(),'label_pending')
    exclude(~rows.is_fraud.isin([0,1]),'invalid_label')
    exclude(labeled.gt(utc(request['as_of_time'])),'label_after_cutoff')
    exclude(created.isna() | labeled.lt(created),'invalid_timestamp')
    exclude(~rows.label_source.isin(settings['label_sources']),'untrusted_label_source')
    exclude(~(created.ge(times['train_start']) & created.lt(times['evaluation_end'])),'outside_data_range')
    records = rows.apply(input_record,axis=1) if len(rows) else pd.Series(dtype=object,index=rows.index)
    exclude(records.isna(),'invalid_or_missing_input')
    source_present = rows.source_dataset.notna() & rows.source_transaction_id.notna()
    # Stable preference for the earliest service copy of a source transaction.
    order = rows.loc[source_present].assign(_created=created).sort_values(['_created','transaction_id'])
    duplicates = order.duplicated(['source_dataset','source_transaction_id'])
    exclude(rows.index.isin(order.index[duplicates]),'duplicate_source_transaction')
    in_train = created.ge(times['train_start']) & created.lt(times['train_end'])
    eligible = reasons.eq('')
    training = eligible & in_train
    new = training & newly_usable(created, labeled, settings)
    fraud = rows.is_fraud.eq(1)
    counts = {'new_confirmed':int(new.sum()), 'new_fraud':int((new & fraud).sum()),
              'train_rows':int(training.sum()), 'train_fraud':int((training & fraud).sum())}
    included, excluded = [], []
    index = rows.set_index('transaction_id').index
    positions = dict(zip(index,rows.index))
    for value in request['selected_transaction_ids']:
        position = positions.get(value)
        reason = 'transaction_not_found' if position is None else reasons.loc[position]
        if position is not None and not reason and not in_train.loc[position]:
            reason = 'held_out_transaction'
        if reason:
            excluded.append({'transaction_id':value,'reason':reason})
        else:
            included.append(value)
    return {'included_transaction_ids':included, 'excluded_transactions':excluded,
            'selected_count':len(request['selected_transaction_ids'])}, counts, rows.loc[eligible], records.loc[eligible]


def prepare_service_snapshot(rows, records, settings, request, output, source_hash):
    with TemporaryDirectory(prefix='service-gold-',dir=output.parent) as staging:
        prepared=Path(staging)/'snapshot'
        as_of=_write_service_snapshot(rows,records,settings,request,prepared,source_hash)
        prepared.rename(output)
    return as_of


def _write_service_snapshot(rows, records, settings, request, output, source_hash):
    from serving.predictor import to_frame
    from fraudops_retraining_demo import write_team_gold

    schema = json.loads(Path(os.environ['FRAUDOPS_INPUT_SCHEMA']).read_text(encoding='utf-8-sig'))
    silver = to_frame(records.tolist(),schema)
    silver.index = rows.index
    origin = utc(settings['train_start'])
    created = pd.to_datetime(rows.created_at,utc=True)
    available = ((pd.to_datetime(rows.labeled_at,utc=True)-origin).dt.total_seconds()//86400).astype(int)
    # Partition by service created_at, retaining feature time values as stored for serving.
    partition_days = ((created-origin).dt.total_seconds()//86400).astype(int)
    if 'day' not in silver:
        silver['day'] = (silver.TransactionDT // 86400).astype(int)
    silver['TransactionID'] = rows.transaction_id.astype('string')
    silver['isFraud'] = rows.is_fraud.astype(int)
    silver['label_status'] = 'confirmed'
    end_days = [int((utc(settings[k])-origin).total_seconds()//86400)-1
                for k in ('train_end','calibration_end','evaluation_end')]
    as_of = int((utc(request['as_of_time'])-origin).total_seconds()//86400)
    audit = write_team_gold(silver,output,days=[0,*end_days],as_of_day=as_of,
        previous_cutoff=-1,maturity_days=0,source_hash=source_hash,file_format='parquet',
        availability_days=available,partition_days=partition_days)
    # Use exact label timestamps for is_new, including a cutoff inside a calendar day.
    is_new = newly_usable(created, pd.to_datetime(rows.labeled_at,utc=True), settings)
    fresh = dict(zip(rows.transaction_id.astype(str), is_new.astype(int)))
    for split in ('train','calibration','validation'):
        path=output/f'{split}.parquet'
        frame=pd.read_parquet(path)
        frame['is_new']=frame.TransactionID.astype(str).map(fresh)
        frame.to_parquet(path,index=False)
    audit.update(label_clock='actual_labeled_at',new_labels_after=settings['new_after'],
                 simulated_label_delay_days=None)
    (output/'snapshot_audit.json').write_text(json.dumps(audit,indent=2),encoding='utf-8')
    return as_of


def train_or_reuse(snapshot, output_root, as_of, candidate_model, reference_version, counts, score_policy):
    """Share completed comparisons for the same immutable inputs across request IDs."""
    from importlib.metadata import version

    ml_source = Path(os.environ['FRAUDOPS_ML_SOURCE'])
    source_files = {
        f'airflow/{name}': Path(__file__).with_name(f'fraudops_retraining_{name}.py')
        for name in ('service', 'candidate', 'team', 'evaluation', 'contract', 'policy')
    }
    for name in ('config.py', 'training/candidates.py', 'training/evaluate.py',
                 'preprocessing/features.py', 'preprocessing/silver.py'):
        source_files[f'ml/{name}'] = ml_source / name
    paths, _ = snapshot_paths(snapshot)
    inputs = {name: sha256(path) for name, path in paths.items()}
    identity = {
        'inputs': inputs, 'as_of_day': as_of, 'candidate_model': candidate_model,
        'reference_version': reference_version,
        # A comparison made at other score points is not reused (서정길 request 12-21).
        'score_policy': score_policy,
        'code': {name: sha256(path) for name, path in source_files.items()},
        'runtime': {name: version(name) for name in
                    ('lightgbm', 'xgboost-cpu', 'scikit-learn', 'pandas', 'numpy')},
    }
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    history = Path(output_root) / 'candidate-comparisons'
    history.mkdir(parents=True, exist_ok=True)
    destination = history / key
    result_path = destination / 'result.json'
    with FileLock(str(history / f'{key}.lock'), timeout=0):
        reused = result_path.is_file()
        if reused:
            result = json.loads(result_path.read_text(encoding='utf-8'))
        else:
            result = run_candidate(snapshot, destination, as_of, candidate_model=candidate_model,
                                   score_policy=score_policy)
        if (result['input_sha256'] != inputs or result.get('score_policy') != score_policy
                or result['status'] not in ('candidate_ready', 'skipped_insufficient_evaluation_labels')
                or result['candidate_model'] != candidate_model or result['as_of_day'] != as_of
                or any(result['counts'][k] != counts[k] for k in
                       ('new_confirmed', 'new_fraud', 'train_rows', 'train_fraud'))):
            raise ValueError('Comparison artifact differs from the prepared snapshot or eligibility counts')
    return result, result_path, key, reused


def resolve_reference_version(configured, stored_contract=None):
    """Choose the serving model that candidates are compared with.

    A number pins that version. 'champion' reads the Registry alias once per request and keeps the
    answer in request.json, so retries of the same request compare against the same version even if
    the alias moves (feedback 12-21: the reference stayed v1 after a promotion).
    """
    if configured is None or (configured.isascii() and configured.isdecimal()):
        return configured
    if configured != 'champion':
        raise ValueError("FRAUDOPS_REFERENCE_VERSION must be a model number or 'champion'")
    if stored_contract is not None:
        return stored_contract['reference_version']
    import mlflow
    from config import REGISTERED_MODEL_NAME

    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    return str(mlflow.MlflowClient().get_model_version_by_alias(REGISTERED_MODEL_NAME, 'champion').version)


def run_service_request(payload, output_root, *, run_id, candidate_model='lightgbm', settings=None,
                        row_loader=None, phase='complete', policy_reader=None):
    if phase not in ('fetch', 'assess', 'execute', 'complete'):
        raise ValueError('Unknown service request phase')
    settings = settings or settings_from_env()
    request, _ = validate_request(payload,settings)
    candidate_model = candidate_model or 'lightgbm'
    from fraudops_retraining_contract import validate_operating_candidate

    if candidate_model != 'both':
        validate_operating_candidate(candidate_model)
    use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
    from config import RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD

    key=hashlib.sha256(request['request_id'].encode()).hexdigest()[:24]
    directory=Path(output_root)/'service-requests'/key
    directory.mkdir(parents=True,exist_ok=True)
    status_path=directory/'status.json'
    schema_path=os.getenv('FRAUDOPS_INPUT_SCHEMA')
    stored=json.loads((directory/'request.json').read_text()) if (directory/'request.json').exists() else None
    contract={'request':request,'settings':settings,'candidate_model':candidate_model,
              'reference_version':resolve_reference_version(os.getenv('FRAUDOPS_REFERENCE_VERSION'),stored),
              'input_schema_sha256':sha256(Path(schema_path)) if schema_path else None,
              # Read once when the request starts and kept in request.json, like reference_version, so
              # later phases and retries compare at the same points after a policy change.
              'score_policy':(stored['score_policy'] if stored and 'score_policy' in stored
                              else resolve_policy(reader=policy_reader))}
    with FileLock(str(directory/'request.lock'),timeout=0):
        contract_path=directory/'request.json'
        if contract_path.exists() and not same_contract(json.loads(contract_path.read_text()), contract):
            raise ValueError('request_id already exists with different inputs')
        write_status(contract_path,contract)
        prior=json.loads(status_path.read_text()) if status_path.exists() else {}
        run_ids=list(dict.fromkeys([*prior.get('dag_run_ids',[]),run_id]))
        if prior.get('state') in ('completed','skipped'):
            prior.update(dag_run_ids=run_ids)
            write_status(status_path,prior)
            return prior
        cache=directory/'source-rows.json'
        evidence_source=prior.get('evidence_source') if cache.exists() else ('injected_fixture' if row_loader else 'mysql')
        status={'request_id':request['request_id'],'dag_run_ids':run_ids,'state':'running',
                'status_path':str(status_path),'evidence_source':evidence_source,'phase':phase}
        write_status(status_path,status)
        try:
            if cache.exists():
                rows=pd.read_json(StringIO(cache.read_text()),orient='table')
            else:
                rows=(row_loader or query_service_rows)(settings,request['selected_transaction_ids'])
                write_status(cache,json.loads(rows.to_json(orient='table',date_format='iso',index=False)))
            if phase == 'fetch':
                status.update(phase='queried', source_sha256=sha256(cache))
                write_status(status_path,status)
                return status
            selection,counts,eligible,records=assess_rows(rows,request,settings)
            missing = training_shortages(counts, RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD)
            status.update(selection=selection,counts=counts,
                required={'new_confirmed':RETRAIN_MIN_NEW_LABELS,'train_fraud':RETRAIN_MIN_NEW_FRAUD},
                missing=missing,
                source_sha256=sha256(cache))
            if any(missing.values()):
                status.update(state='skipped',reason='skipped_insufficient_labels')
            elif not selection['included_transaction_ids']:
                status.update(state='skipped',reason='no_eligible_selected_transactions')
            elif phase == 'assess':
                status.update(phase='validated')
            else:
                snapshot=directory/'snapshot'
                if not snapshot.exists():
                    as_of=prepare_service_snapshot(eligible,records,settings,request,snapshot,sha256(cache))
                else:
                    as_of=json.loads((snapshot/'snapshot_audit.json').read_text())['as_of_day']
                if not ((snapshot/'reference.json').exists() and (snapshot/'reference_scores.csv').exists()):
                    from fraudops_retraining_team import score_registered_reference
                    # Interrupted exports are regenerated before training; no candidate exists yet.
                    for name in ('reference.json','reference_scores.csv'):
                        (snapshot/name).unlink(missing_ok=True)
                    score_registered_reference(snapshot,as_of,contract['reference_version'],
                        Path(os.environ['FRAUDOPS_MODEL_ARTIFACTS']),model_uri=os.getenv('FRAUDOPS_REFERENCE_MODEL_URI'))
                result, result_path, comparison_key, reused = train_or_reuse(
                    snapshot, output_root, as_of, candidate_model, contract['reference_version'], counts,
                    contract['score_policy'])
                status.update(state='skipped' if result['status'].startswith('skipped_') else 'completed',
                              reason=result['status'],comparison=result.get('comparison'),
                              result_path=str(result_path), comparison_key=comparison_key,
                              reused_comparison=reused, comparison_context={
                                  'evaluation_start': utc(settings['calibration_end']).isoformat(),
                                  'evaluation_end': utc(settings['evaluation_end']).isoformat(),
                                  'data_source': evidence_source,
                                  'reference_version': contract['reference_version'],
                                  'score_policy': contract['score_policy'],
                              })
            write_status(status_path,status)
            return status
        except BaseException as error:  # AirflowTaskTimeout derives from BaseException; the status must not stay running
            status.update(state='failed', **failure_fields(error, status.get('phase', phase)))
            write_status(status_path,status)
            raise


def main():
    import argparse

    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--request-file',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--run-id',required=True)
    args=parser.parse_args()
    payload=json.loads(args.request_file.read_text(encoding='utf-8-sig'))
    print(json.dumps(run_service_request(payload,args.output,run_id=args.run_id),ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
