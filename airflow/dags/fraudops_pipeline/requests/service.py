"""Service requests: an administrator selects service transactions, the run reads MySQL itself."""

from io import StringIO
import json
import os
from pathlib import Path

from filelock import FileLock
import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256, short_key, write_json
from fraudops_pipeline.core.times import utc
from fraudops_pipeline.data.service_rows import assess_rows, prepare_service_snapshot, query_service_rows
from fraudops_pipeline.data.snapshot import training_shortages
from fraudops_pipeline.modeling.comparison_store import train_or_reuse
from fraudops_pipeline.modeling.reference import score_registered_reference
from fraudops_pipeline.rules.error_codes import failure_fields
from fraudops_pipeline.rules.model_contract import validate_operating_candidate
from fraudops_pipeline.rules.score_policy import resolve_policy, same_contract
from fraudops_pipeline.rules.service_request import settings_from_env, validate_request
from fraudops_pipeline.rules.team_ml import use_ml_source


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
    if candidate_model != 'both':
        validate_operating_candidate(candidate_model)
    use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
    from config import RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD

    key=short_key(request['request_id'])
    directory=Path(output_root)/'service-requests'/key
    directory.mkdir(parents=True,exist_ok=True)
    status_path=directory/'status.json'
    schema_path=os.getenv('FRAUDOPS_INPUT_SCHEMA')
    stored=read_json(directory/'request.json') if (directory/'request.json').exists() else None
    contract={'request':request,'settings':settings,'candidate_model':candidate_model,
              'reference_version':resolve_reference_version(os.getenv('FRAUDOPS_REFERENCE_VERSION'),stored),
              'input_schema_sha256':sha256(Path(schema_path)) if schema_path else None,
              # Read once when the request starts and kept in request.json, like reference_version, so
              # later phases and retries compare at the same points after a policy change.
              'score_policy':(stored['score_policy'] if stored and 'score_policy' in stored
                              else resolve_policy(reader=policy_reader))}
    with FileLock(str(directory/'request.lock'),timeout=0):
        contract_path=directory/'request.json'
        if contract_path.exists() and not same_contract(read_json(contract_path), contract):
            raise ValueError('request_id already exists with different inputs')
        write_json(contract_path,contract)
        prior=read_json(status_path) if status_path.exists() else {}
        run_ids=list(dict.fromkeys([*prior.get('dag_run_ids',[]),run_id]))
        if prior.get('state') in ('completed','skipped'):
            prior.update(dag_run_ids=run_ids)
            write_json(status_path,prior)
            return prior
        cache=directory/'source-rows.json'
        evidence_source=prior.get('evidence_source') if cache.exists() else ('injected_fixture' if row_loader else 'mysql')
        status={'request_id':request['request_id'],'dag_run_ids':run_ids,'state':'running',
                'status_path':str(status_path),'evidence_source':evidence_source,'phase':phase}
        write_json(status_path,status)
        try:
            if cache.exists():
                rows=pd.read_json(StringIO(cache.read_text(encoding='utf-8')),orient='table')
            else:
                rows=(row_loader or query_service_rows)(settings,request['selected_transaction_ids'])
                write_json(cache,json.loads(rows.to_json(orient='table',date_format='iso',index=False)))
            if phase == 'fetch':
                status.update(phase='queried', source_sha256=sha256(cache))
                write_json(status_path,status)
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
                    as_of=read_json(snapshot/'snapshot_audit.json')['as_of_day']
                if not ((snapshot/'reference.json').exists() and (snapshot/'reference_scores.csv').exists()):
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
            write_json(status_path,status)
            return status
        except BaseException as error:  # AirflowTaskTimeout derives from BaseException; the status must not stay running
            status.update(state='failed', **failure_fields(error, status.get('phase', phase)))
            write_json(status_path,status)
            raise
