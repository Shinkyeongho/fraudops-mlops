"""Score the evaluation period with the model that candidates are compared with."""

import json
import os

import pandas as pd

from fraudops_pipeline.core.files import sha256
from fraudops_pipeline.data.snapshot import load_features, load_labels, snapshot_paths
from fraudops_pipeline.modeling.evaluation import checked_scores, pick_threshold
from fraudops_pipeline.rules.model_contract import validate_operating_candidate


def score_registered_reference(snapshot, as_of_day, version, artifacts_root, model_uri=None):
    import mlflow
    from serving.predictor import FraudPredictor

    scores_path = snapshot / 'reference_scores.csv'
    meta_path = snapshot / 'reference.json'
    if scores_path.exists() or meta_path.exists():
        raise FileExistsError('Reference already present; use a fresh snapshot')
    if not (str(version).isascii() and str(version).isdecimal() and int(version) > 0):
        raise ValueError('Reference requires a positive numeric model version')
    if model_uri is None:
        mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    _, ext = snapshot_paths(snapshot)
    validation_path = snapshot / f'validation.{ext}'
    validation = load_labels(validation_path, as_of_day)
    silver = pd.read_parquet(snapshot / 'validation_silver.parquet')
    silver['TransactionID'] = silver.TransactionID.astype('string')
    silver = silver.set_index('TransactionID', drop=False, verify_integrity=True)
    if set(silver.index) != set(validation.TransactionID):
        raise ValueError('Silver reference rows differ from evaluation transaction IDs')
    model = FraudPredictor.load(version, artifacts_root=str(artifacts_root), model_uri=model_uri)
    model.self_check()
    algorithm = validate_operating_candidate(model.meta['algorithm'])
    silver = silver.loc[validation.TransactionID]
    risks = []
    for start in range(0, len(silver), 1000):
        rows = silver.iloc[start:start + 1000].astype(object)
        risks.extend(model.score(rows.where(rows.notna(), None).to_dict(orient='records')))
    pd.DataFrame({'TransactionID': validation.TransactionID, 'risk_score': checked_scores(risks)}).to_csv(
        scores_path, index=False)
    kind = 'verified_v1_export' if model_uri and algorithm == 'lightgbm' else f'mlflow_{algorithm}'
    meta = {'kind': kind, 'algorithm': algorithm,
            'model_version': version, 'as_of_day': as_of_day,
            'validation_sha256': sha256(validation_path)}
    meta_path.write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return {**meta, 'scored_rows': len(risks)}


def score_reference(snapshot, as_of_day, *, mlflow_version=None, threshold=None):
    """Score a CSV snapshot with a deployed MLflow version, or with a simple baseline without a version."""
    reference_meta = snapshot / 'reference.json'
    reference_scores = snapshot / 'reference_scores.csv'
    if reference_meta.exists() or reference_scores.exists():
        raise FileExistsError('Reference already present. Prepare a new snapshot.')
    names = load_features(snapshot / 'feature_list.json')
    validation_path = snapshot / 'validation.csv'
    validation = load_labels(validation_path, as_of_day)
    if mlflow_version is None:
        model, meta = fit_offline_baseline(snapshot, names, as_of_day)
    else:
        model, meta = load_deployed_model(names, mlflow_version, threshold)
    checked_scores([meta['threshold']])
    scores = checked_scores(model.predict_proba(validation[names])[:, 1])
    meta.update({'validation_sha256': sha256(validation_path), 'as_of_day': as_of_day})
    pd.DataFrame({'TransactionID': validation.TransactionID, 'risk_score': scores}).to_csv(
        reference_scores, index=False)
    reference_meta.write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return {**meta, 'scored_rows': len(scores)}


def fit_offline_baseline(snapshot, names, as_of_day):
    """Logistic regression, only for trying the comparison without a deployed model."""
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    training = load_labels(snapshot / 'train.csv', as_of_day, require_new=True)
    calibration = load_labels(snapshot / 'calibration.csv', as_of_day)
    model = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(),
                          LogisticRegression(max_iter=300))
    model.fit(training[names].replace([float('inf'), float('-inf')], float('nan')), training.isFraud)
    if model[-1].n_iter_.max() >= model[-1].max_iter:
        raise ValueError('Offline baseline did not converge')
    threshold = pick_threshold(calibration.isFraud, model.predict_proba(calibration[names])[:, 1])
    return model, {'kind': 'offline_baseline', 'model_version': 'offline-logistic', 'threshold': threshold}


def load_deployed_model(names, mlflow_version, threshold):
    import mlflow
    import mlflow.lightgbm

    if threshold is None or mlflow_version < 1:
        raise ValueError('Provide the positive deployed model version and its fixed threshold')
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    version = str(mlflow_version)
    model = mlflow.lightgbm.load_model(f'models:/fraud-model/{version}')
    if list(model.feature_name_) != names:
        raise ValueError('Snapshot feature names and order differ from the reference model')
    return model, {'kind': 'mlflow_lightgbm', 'model_version': version, 'threshold': threshold}
