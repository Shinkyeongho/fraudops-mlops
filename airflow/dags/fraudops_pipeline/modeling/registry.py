"""Publish a validated candidate package without changing the production alias."""

import hashlib
import json
from os import environ
from pathlib import Path
import pickle
import shutil
from tempfile import TemporaryDirectory

import joblib
import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.data.snapshot import load_features, load_labels, snapshot_paths
from fraudops_pipeline.modeling.evaluation import align_scores
from fraudops_pipeline.modeling.versions import mlflow_tags
from fraudops_pipeline.rules.model_contract import validate_model_features, validate_operating_candidate
from fraudops_pipeline.rules.score_policy import current_policy, policy_change


def write_bundle_manifest(package):
    """Record the SHA-256 of every bundle file, as ml/training/package.py does for the initial model.

    FraudPredictor.load compares these hashes before unpickling feature_builder.pkl, so a damaged
    or swapped retraining bundle stops with ScoreError instead of being served.
    """
    from serving.predictor import MANIFEST, file_sha256

    hashes = {path.name: file_sha256(path) for path in sorted(package.iterdir()) if path.name != MANIFEST}
    (package / MANIFEST).write_text(json.dumps(hashes, indent=1), encoding='utf-8')
    return hashes


class PolicyChanged(ValueError):
    """The candidate was compared at score points that are no longer in force."""


def check_policy_current(result, policy_now=None):
    """Stop registration when the comparison's policy version differs from the policy in force now."""
    compared = result.get('score_policy')
    if compared is None:
        raise PolicyChanged('The comparison result has no score policy; compare the candidate again')
    change = policy_change(compared, policy_now or current_policy(compared))
    if change is not None:
        raise PolicyChanged('Score policy changed after the comparison ({compared_policy_version} -> '
                            '{current_policy_version}); compare the candidate again'.format(**change))


def register_challenger(snapshot, candidate, artifacts_root, *, policy_now=None):
    """Check the candidate, create its model version, publish its serving files, then move the alias.

    Every step can be repeated: a retry finds the version by its run key and the files by the version
    number. The alias moves last, so it never points to a version without verified files. The champion
    alias is not touched; promoting is an administrator's decision.
    """
    import mlflow
    from config import REGISTERED_MODEL_NAME
    from serving.predictor import FraudPredictor

    result = approved_result(snapshot, candidate, policy_now)
    algorithm = result['candidate_model']
    samples = serving_samples(snapshot, candidate, result['as_of_day'])
    model, builder, key = load_candidate(candidate, result['input_sha256'])
    feature_contract = validate_model_features(model, builder, algorithm)
    meta = {'model_name': REGISTERED_MODEL_NAME, 'algorithm': algorithm,
            'policy_metrics': result['policy_metrics'], 'score_policy': result['score_policy'],
            'experiment_key': key, 'versions': result.get('versions'),
            'reference_version': result['comparison']['reference_version'], 'feature_contract': feature_contract}
    schema = read_json(snapshot / 'input_schema.json')
    FraudPredictor(model, builder, schema, meta, samples).self_check()  # before anything is registered

    mlflow.set_tracking_uri(environ['MLFLOW_TRACKING_URI'])
    client = mlflow.MlflowClient()
    version = find_or_create_version(client, REGISTERED_MODEL_NAME, key, model, algorithm, candidate,
                                     run_tags=mlflow_tags(result))

    destination = artifacts_root / str(version.version)
    if not destination.exists():
        publish_package(destination, snapshot, candidate, {**meta, 'model_version': str(version.version)}, samples)
    predictor = FraudPredictor.load(version.version, artifacts_root=str(artifacts_root))
    reloaded_contract = validate_model_features(predictor.model, predictor.fb, algorithm)
    if reloaded_contract != feature_contract:
        raise ValueError('Registered model feature contract differs from the candidate')
    if predictor.meta.get('experiment_key') != key:
        raise ValueError('Serving artifact directory already contains a different run')
    verification = predictor.self_check()
    client.log_artifacts(version.run_id, str(destination), artifact_path='serving')
    point_challenger(client, REGISTERED_MODEL_NAME, version.version)
    return {'model_version': str(version.version), 'mlflow_run_id': version.run_id,
            'artifacts': str(destination), 'self_check': verification, 'feature_contract': reloaded_contract}


def approved_result(snapshot, candidate, policy_now):
    """The comparison result, if it passed, on this snapshot and at the score points in force now."""
    result = read_json(candidate / 'result.json')
    validate_operating_candidate(result['candidate_model'])
    comparison = result['comparison']
    if not comparison.get('approved') or comparison['status'] != 'serving_review_required':
        raise ValueError('Candidate needs a passing team comparison before registration')
    check_policy_current(result, policy_now)
    paths, _ = snapshot_paths(snapshot)
    if {name: sha256(path) for name, path in paths.items()} != result['input_sha256']:
        raise ValueError('Candidate was evaluated on a different snapshot')
    return result


def serving_samples(snapshot, candidate, as_of_day):
    """Three normal and two fraud transactions with the scores that the serving model must reproduce."""
    _, ext = snapshot_paths(snapshot)
    validation = load_labels(snapshot / f'validation.{ext}', as_of_day)
    scores = pd.read_csv(candidate / 'candidate_scores.csv', dtype={'TransactionID': 'string'})
    risk = pd.Series(align_scores(validation.TransactionID, scores), index=validation.TransactionID)
    sample_ids = pd.concat([validation.loc[validation.isFraud.eq(0)].head(3),
                            validation.loc[validation.isFraud.eq(1)].head(2)]).TransactionID
    if len(sample_ids) != 5:
        raise ValueError('The serving verification package requires three normal and two fraud samples')
    silver = pd.read_parquet(snapshot / 'validation_silver.parquet')
    silver['TransactionID'] = silver.TransactionID.astype('string')
    silver = silver.set_index('TransactionID', drop=False, verify_integrity=True)
    if set(silver.index) != set(validation.TransactionID):
        raise ValueError('Serving samples and evaluation rows differ')
    rows = silver.loc[sample_ids].copy()
    # The serving predictor consumes record values and casts them using the trained input schema.
    rows['TransactionID'] = rows.TransactionID.astype('int64')
    records = json.loads(rows.to_json(orient='records', double_precision=15))
    return [{'input': record, 'expected_score': float(risk.loc[transaction_id])}
            for transaction_id, record in zip(sample_ids, records)]


def load_candidate(candidate, input_hashes):
    """The model, its preprocessor and a key that is the same whenever the same model is registered again."""
    builder_path = candidate / 'feature_builder.pkl'
    model_path = candidate / 'candidate_model.joblib'
    with builder_path.open('rb') as artifact:
        builder = pickle.load(artifact)
    names = load_features(candidate / 'feature_list.json')
    if list(builder.feature_names) != names or sha256(builder_path) != input_hashes['feature_builder.pkl']:
        raise ValueError('Candidate preprocessor does not match the evaluated feature contract')
    key = hashlib.sha256(json.dumps([input_hashes, sha256(model_path)], sort_keys=True).encode()).hexdigest()
    return joblib.load(model_path), builder, key


def find_or_create_version(client, model_name, key, model, algorithm, candidate, *, run_tags=None):
    import mlflow
    import mlflow.lightgbm
    import mlflow.sklearn
    from mlflow.exceptions import MlflowException

    try:
        client.get_registered_model(model_name)
    except MlflowException as exc:
        if exc.error_code != 'RESOURCE_DOES_NOT_EXIST':
            raise
        client.create_registered_model(model_name)
    for version in client.search_model_versions(f"name = '{model_name}'"):
        if version.tags.get('fraudops_run_key') == key:
            return version
    mlflow.set_experiment('fraudops-retraining')
    with mlflow.start_run(run_name=key[:12], tags=run_tags) as run:
        if algorithm == 'lightgbm':
            info = mlflow.lightgbm.log_model(model, name='model')
        else:
            info = mlflow.sklearn.log_model(model, name='model', serialization_format='cloudpickle')
        mlflow.log_artifact(str(candidate / 'result.json'))
        # A 3.18 server refuses a 'models:/m-...' source without the ID of that model.
        return client.create_model_version(model_name, info.model_uri, run.info.run_id,
                                           tags={'fraudops_run_key': key}, model_id=info.model_id)


def publish_package(destination, snapshot, candidate, meta, samples):
    """Build the serving folder aside, score the samples with it, then move it into place in one step."""
    from serving.predictor import FraudPredictor

    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='challenger-', dir=destination.parent) as staging:
        package = Path(staging) / destination.name
        package.mkdir()
        shutil.copyfile(candidate / 'feature_builder.pkl', package / 'feature_builder.pkl')
        shutil.copyfile(candidate / 'feature_list.json', package / 'feature_list.json')
        shutil.copyfile(snapshot / 'input_schema.json', package / 'input_schema.json')
        (package / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
        (package / 'samples.json').write_text(json.dumps(samples, indent=2), encoding='utf-8')
        write_bundle_manifest(package)
        staged = FraudPredictor.load(destination.name, artifacts_root=staging)
        validate_model_features(staged.model, staged.fb, meta['algorithm'])
        staged.self_check()
        package.rename(destination)


def point_challenger(client, model_name, version):
    """Move the alias forward only: a retry of an older run must not replace a newer challenger."""
    from mlflow.exceptions import MlflowException

    try:
        current = client.get_model_version_by_alias(model_name, 'challenger')
    except MlflowException as exc:
        if exc.error_code != 'INVALID_PARAMETER_VALUE':  # MLflow's answer when the alias does not exist
            raise
        current = None
    if current is None or int(current.version) < int(version):
        client.set_registered_model_alias(model_name, 'challenger', version)
