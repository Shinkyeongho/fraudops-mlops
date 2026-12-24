"""Read the team ML routines without copying their preprocessing or policy."""

import argparse
import json
from decimal import Decimal, InvalidOperation
from os import environ
from pathlib import Path
import shutil
import sys

import pandas as pd

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_retraining_candidate import load_labels, snapshot_paths
from fraudops_retraining_evaluation import align_scores, checked_scores
from fraudops_retraining_contract import reference_algorithm, validate_operating_candidate
from fraudops_retraining_policy import default_policy, policy_arguments, policy_bands, policy_from_arguments


def use_ml_source(source):
    source = Path(source).resolve()
    if not (source / 'config.py').is_file():
        raise ValueError(f'Expected the team ml directory: {source}')
    sys.path.insert(0, str(source))


def compare_policy(labels, reference, candidate, score_policy=None):
    from training.evaluate import policy_metrics, score_band

    policy = score_policy or default_policy()
    starts = policy_bands(policy)
    y = labels.isFraud.to_numpy()
    amounts = None
    if 'TransactionAmt' in labels:
        try:
            amounts = [Decimal(str(value)) for value in labels.TransactionAmt]
        except InvalidOperation as error:
            raise ValueError('Evaluation amounts must be finite nonnegative numbers') from error
        if any(not value.is_finite() or value < 0 for value in amounts):
            raise ValueError('Evaluation amounts must be finite nonnegative numbers')

    def summarize(scores):
        risk = align_scores(labels.TransactionID, scores)
        metrics = policy_metrics(y, risk, starts, policy['policy_version'])
        bands = score_band(risk, starts)
        missed = (y == 1) & (bands != 'step_up_auth') & (bands != 'block')
        matrices = {}
        for name, hit in (('at_auth', (bands == 'step_up_auth') | (bands == 'block')),
                          ('at_block', bands == 'block')):
            matrices[name] = {'tn': int(((y == 0) & ~hit).sum()),
                              'fp': int(((y == 0) & hit).sum()),
                              'fn': int(((y == 1) & ~hit).sum()),
                              'tp': int(((y == 1) & hit).sum())}
        missed_amount = (str(sum((amount for amount, selected in zip(amounts, missed) if selected), Decimal('0')))
                         if amounts is not None else None)
        return {
            'metrics': metrics,
            'fraud_below_auth': int(missed.sum()),
            'fraud_below_auth_amount': missed_amount,
            'amount_status': 'available' if amounts is not None else 'missing_evaluation_amount',
            'confusion_matrices': {**matrices,
                                   # Earlier names, same values, until the screen reads at_auth/at_block.
                                   'at_71': matrices['at_auth'], 'at_81': matrices['at_block']},
            'normal_blocked': int(((y == 0) & (bands == 'block')).sum()),
            'pass_requests': int((bands == 'step_up_auth').sum()),
            # Earlier names (request item 4). Counted at the run's auth point, whatever the name says.
            'fraud_below_71': int(missed.sum()),
            'fraud_below_71_amount': missed_amount,
        }

    return {'evaluation_rows': len(labels), 'evaluation_fraud': int((y == 1).sum()),
            'amount_column': 'TransactionAmt', 'amount_unit': 'source_transaction_amount',
            'score_policy': policy, 'reference': summarize(reference), 'candidate': summarize(candidate)}


def make_model(kind, pos_weight):
    if kind in ('lightgbm', 'xgboost'):
        from training.candidates import make_candidate

        return make_candidate(kind, pos_weight)
    if kind == 'pytorch_mlp':
        from training.torch_model import TorchMLPClassifier

        return TorchMLPClassifier(pos_weight=pos_weight)
    raise ValueError(f'Unknown team candidate algorithm: {kind}')


def fit_team_candidate(snapshot, data, bundle, as_of_day, kind, score_policy=None):
    import joblib
    import numpy as np
    from sklearn.metrics import average_precision_score
    from training.evaluate import approve, metrics, pick_threshold, policy_metrics

    train, validation, names, calibration = data
    score_policy = score_policy or default_policy()
    if calibration is None:
        raise ValueError('Team candidates require a separate cutoff-selection split')
    if not (snapshot / 'feature_builder.pkl').is_file():
        raise ValueError('Team candidates require their fitted FeatureBuilder')
    pos_weight = float(train.isFraud.eq(0).sum() / train.isFraud.eq(1).sum())
    model = make_model(kind, pos_weight)
    model.fit(train[names], train.isFraud.to_numpy(dtype=int))
    y_val = validation.isFraud.to_numpy(dtype=int)
    risk = checked_scores(model.predict_proba(validation[names])[:, 1])
    policy = policy_metrics(y_val, risk, policy_bands(score_policy), score_policy['policy_version'])
    selection_scores = checked_scores(model.predict_proba(calibration[names])[:, 1])
    threshold = pick_threshold(calibration.isFraud, selection_scores)
    candidate = pd.DataFrame({'TransactionID': validation.TransactionID, 'risk_score': risk})
    candidate.to_csv(bundle / 'candidate_scores.csv', index=False)
    joblib.dump(model, bundle / 'candidate_model.joblib')
    recovered = joblib.load(bundle / 'candidate_model.joblib')
    np.testing.assert_allclose(recovered.predict_proba(validation[names])[:, 1], risk, rtol=0, atol=1e-7)
    for name in ('feature_builder.pkl', 'feature_list.json'):
        shutil.copyfile(snapshot / name, bundle / name)

    # XGBoost uses a NaN missing-value sentinel; retain it as text in strict JSON.
    params = model.get_params() if hasattr(model, 'get_params') else {}
    params = {name: str(value) if isinstance(value, float) and not np.isfinite(value) else value
              for name, value in params.items()}
    report = {'selection_ap': float(average_precision_score(calibration.isFraud, selection_scores)),
              'params': params,
              'metrics': {**metrics(y_val, risk, threshold), 'threshold_source': 'calibration',
                          'round_trip_verified': True}, 'policy_metrics': policy,
              'comparison': {'status': 'not_evaluated', 'reason': 'reference_scores_missing'}}
    reference_meta = snapshot / 'reference.json'
    reference_scores = snapshot / 'reference_scores.csv'
    if reference_meta.exists() or reference_scores.exists():
        _, ext = snapshot_paths(snapshot)
        meta = read_json(reference_meta)
        version = str(meta['model_version'])
        algorithm = reference_algorithm(meta)
        if meta['validation_sha256'] != sha256(snapshot / f'validation.{ext}') or meta['as_of_day'] != as_of_day:
            raise ValueError('Reference was scored on a different evaluation snapshot')
        reference = pd.read_csv(reference_scores, dtype={'TransactionID': 'string'})
        report['comparison'] = compare_policy(validation, reference, candidate, score_policy)
        accepted, reason = approve(policy, report['comparison']['reference']['metrics'])
        report['comparison'].update({'status': 'serving_review_required' if accepted else 'rejected_metrics',
                                     'approved': accepted, 'reason': reason, 'reference_version': version,
                                     'source': meta['kind'], 'reference_algorithm': algorithm})
    return report


def fit_candidate_group(snapshot, data, bundle, as_of_day, summary, score_policy=None):
    from config import (APPROVE_MAX_BLOCK_RATE_CHANGE, APPROVE_MAX_PRECISION_DROP,
                        APPROVE_MAX_RECALL_DROP, APPROVE_MIN_PR_AUC_GAIN, CANDIDATE_MODELS)
    from training.evaluate import select_candidate

    if not all((snapshot / name).is_file() for name in ('reference.json', 'reference_scores.csv')):
        raise ValueError('Two-candidate comparison requires fixed reference scores and metadata')
    reports = {}
    for kind in CANDIDATE_MODELS:
        directory = bundle / kind
        directory.mkdir()
        report = fit_team_candidate(snapshot, data, directory, as_of_day, kind, score_policy)
        reports[kind] = report
    reference = reports[CANDIDATE_MODELS[0]]['comparison']['reference']
    selection = select_candidate(
        {kind: {'selection_ap': report['selection_ap'], 'policy': report['policy_metrics']}
         for kind, report in reports.items()}, reference['metrics'])
    selection['approval_limits'] = {
        'minimum_ap_gain': APPROVE_MIN_PR_AUC_GAIN,
        'maximum_recall_drop_at_auth_and_block': APPROVE_MAX_RECALL_DROP,
        'maximum_precision_drop_at_block': APPROVE_MAX_PRECISION_DROP,
        'maximum_relative_block_rate_change': APPROVE_MAX_BLOCK_RATE_CHANGE,
        # Earlier names, same limits, until the screen reads the role names (request item 4).
        'maximum_recall_drop_at_71_and_81': APPROVE_MAX_RECALL_DROP,
        'maximum_precision_drop_at_81': APPROVE_MAX_PRECISION_DROP,
    }
    for kind, report in reports.items():
        selection['candidates'][kind]['policy_counts'] = {
            key: value for key, value in report['comparison']['candidate'].items() if key != 'metrics'}
        selection['candidates'][kind]['result_path'] = f'{kind}/result.json'
    for kind, report in reports.items():
        candidate_result = {**summary, **report, 'candidate_model': kind, 'status': 'candidate_ready',
                            'selection': selection}
        (bundle / kind / 'result.json').write_text(
            json.dumps(candidate_result, ensure_ascii=False, indent=2), encoding='utf-8')
    comparison = reports[CANDIDATE_MODELS[0]]['comparison']
    return {'comparison': {**selection, 'approved': selection['selected'] is not None,
            'status': 'serving_review_required' if selection['selected'] else 'rejected_metrics',
            'evaluation_rows': comparison['evaluation_rows'],
            'evaluation_fraud': comparison['evaluation_fraud'],
            'amount_column': comparison['amount_column'], 'amount_unit': comparison['amount_unit'],
            'reference_version': comparison['reference_version'],
            'reference_algorithm': comparison['reference_algorithm'],
            'score_policy': comparison['score_policy'], 'reference': reference}}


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
        mlflow.set_tracking_uri(environ['MLFLOW_TRACKING_URI'])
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


def main():
    parser = argparse.ArgumentParser(description='Summarize two score CSVs using the team payment policy.')
    parser.add_argument('validation', type=Path)
    parser.add_argument('reference_scores', type=Path)
    parser.add_argument('candidate_scores', type=Path)
    parser.add_argument('--as-of-day', type=int, required=True)
    parser.add_argument('--ml-source', type=Path, required=True)
    policy_arguments(parser)
    args = parser.parse_args()
    use_ml_source(args.ml_source)
    policy = policy_from_arguments(args)
    labels = load_labels(args.validation, args.as_of_day)
    if labels.isFraud.nunique() != 2:
        raise ValueError('Evaluation requires confirmed labels from both classes')
    reference = pd.read_csv(args.reference_scores, dtype={'TransactionID': 'string'})
    candidate = pd.read_csv(args.candidate_scores, dtype={'TransactionID': 'string'})
    result = compare_policy(labels, reference, candidate, policy)
    print(json.dumps({**result, 'as_of_day': args.as_of_day,
                      'validation_sha256': sha256(args.validation)}, indent=2))


if __name__ == '__main__':
    main()
