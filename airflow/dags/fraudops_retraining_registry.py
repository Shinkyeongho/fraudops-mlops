"""Publish a validated candidate package without changing the production alias."""

import argparse
import hashlib
import json
from os import environ
from pathlib import Path
import pickle
import shutil
from tempfile import TemporaryDirectory

import joblib
import pandas as pd

from fraudops_retraining_candidate import load_features, load_labels, sha256, snapshot_paths
from fraudops_retraining_evaluation import align_scores
from fraudops_retraining_team import use_ml_source
from fraudops_retraining_contract import validate_model_features, validate_operating_candidate
from fraudops_retraining_policy import current_policy, policy_change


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
    """The candidate was compared at score points that are no longer current (서정길 request 12-21, item 5)."""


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
    import mlflow
    import mlflow.lightgbm
    import mlflow.sklearn
    from config import REGISTERED_MODEL_NAME
    from mlflow.exceptions import MlflowException
    from serving.predictor import FraudPredictor

    result = json.loads((candidate / 'result.json').read_text(encoding='utf-8'))
    algorithm = validate_operating_candidate(result['candidate_model'])
    comparison = result['comparison']
    if not comparison.get('approved') or comparison['status'] != 'serving_review_required':
        raise ValueError('Candidate needs a passing team comparison before registration')
    check_policy_current(result, policy_now)
    paths, ext = snapshot_paths(snapshot)
    if {name: sha256(path) for name, path in paths.items()} != result['input_sha256']:
        raise ValueError('Candidate was evaluated on a different snapshot')
    validation = load_labels(snapshot / f'validation.{ext}', result['as_of_day'])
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
    sample_rows = silver.loc[sample_ids].copy()
    # The serving predictor consumes record values and casts them using the trained input schema.
    sample_rows['TransactionID'] = sample_rows.TransactionID.astype('int64')
    samples = json.loads(sample_rows.to_json(orient='records', double_precision=15))
    samples = [{'input': row, 'expected_score': float(risk.loc[txn_id])}
               for txn_id, row in zip(sample_ids, samples)]

    names_path = candidate / 'feature_list.json'
    builder_path = candidate / 'feature_builder.pkl'
    model_path = candidate / 'candidate_model.joblib'
    with builder_path.open('rb') as artifact:
        builder = pickle.load(artifact)
    names = load_features(names_path)
    if list(builder.feature_names) != names or sha256(builder_path) != result['input_sha256']['feature_builder.pkl']:
        raise ValueError('Candidate preprocessor does not match the evaluated feature contract')
    key = hashlib.sha256(json.dumps([result['input_sha256'], sha256(model_path)], sort_keys=True).encode()).hexdigest()
    model = joblib.load(model_path)
    feature_contract = validate_model_features(model, builder, algorithm)
    schema = json.loads((snapshot / 'input_schema.json').read_text(encoding='utf-8'))
    base_meta = {'model_name': REGISTERED_MODEL_NAME, 'algorithm': algorithm,
                 'policy_metrics': result['policy_metrics'], 'score_policy': result['score_policy'],
                 'experiment_key': key,
                 'reference_version': comparison['reference_version'], 'feature_contract': feature_contract}
    FraudPredictor(model, builder, schema, base_meta, samples).self_check()

    mlflow.set_tracking_uri(environ['MLFLOW_TRACKING_URI'])
    client = mlflow.MlflowClient()
    try:
        client.get_registered_model(REGISTERED_MODEL_NAME)
    except MlflowException as exc:
        if exc.error_code != 'RESOURCE_DOES_NOT_EXIST':
            raise
        client.create_registered_model(REGISTERED_MODEL_NAME)
    versions = client.search_model_versions(f"name = '{REGISTERED_MODEL_NAME}'")
    version = next((item for item in versions if item.tags.get('fraudops_run_key') == key), None)
    if version is None:
        mlflow.set_experiment('fraudops-retraining')
        with mlflow.start_run(run_name=key[:12]) as run:
            if algorithm == 'lightgbm':
                info = mlflow.lightgbm.log_model(model, name='model')
            else:
                info = mlflow.sklearn.log_model(model, name='model', serialization_format='cloudpickle')
            mlflow.log_artifact(str(candidate / 'result.json'))
            version = client.create_model_version(REGISTERED_MODEL_NAME, info.model_uri, run.info.run_id,
                                                  tags={'fraudops_run_key': key})

    artifacts_root.mkdir(parents=True, exist_ok=True)
    destination = artifacts_root / str(version.version)
    if not destination.exists():
        with TemporaryDirectory(prefix='challenger-', dir=artifacts_root) as staging:
            package = Path(staging) / str(version.version)
            package.mkdir()
            shutil.copyfile(builder_path, package / 'feature_builder.pkl')
            shutil.copyfile(names_path, package / 'feature_list.json')
            shutil.copyfile(snapshot / 'input_schema.json', package / 'input_schema.json')
            (package / 'meta.json').write_text(json.dumps({**base_meta, 'model_version': str(version.version)},
                                                         indent=2), encoding='utf-8')
            (package / 'samples.json').write_text(json.dumps(samples, indent=2), encoding='utf-8')
            write_bundle_manifest(package)
            staged = FraudPredictor.load(version.version, artifacts_root=staging)
            validate_model_features(staged.model, staged.fb, algorithm)
            staged.self_check()
            package.rename(destination)
    predictor = FraudPredictor.load(version.version, artifacts_root=str(artifacts_root))
    reloaded_contract = validate_model_features(predictor.model, predictor.fb, algorithm)
    if reloaded_contract != feature_contract:
        raise ValueError('Registered model feature contract differs from the candidate')
    if predictor.meta.get('experiment_key') != key:
        raise ValueError('Serving artifact directory already contains a different run')
    verification = predictor.self_check()
    client.log_artifacts(version.run_id, str(destination), artifact_path='serving')
    try:
        current = client.get_model_version_by_alias(REGISTERED_MODEL_NAME, 'challenger')
    except MlflowException as exc:
        if exc.error_code != 'INVALID_PARAMETER_VALUE':
            raise
        current = None
    if current is None or int(current.version) < int(version.version):
        client.set_registered_model_alias(REGISTERED_MODEL_NAME, 'challenger', version.version)
    return {'model_version': str(version.version), 'mlflow_run_id': version.run_id,
            'artifacts': str(destination), 'self_check': verification, 'feature_contract': reloaded_contract}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--ml-source', type=Path, required=True)
    parser.add_argument('--artifacts-root', type=Path, required=True)
    args = parser.parse_args()
    use_ml_source(args.ml_source)
    print(json.dumps(register_challenger(args.snapshot, args.candidate, args.artifacts_root), indent=2))


if __name__ == '__main__':
    main()
