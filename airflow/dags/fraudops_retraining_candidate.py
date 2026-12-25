"""Offline candidate training using fixed, time-ordered feature snapshots."""

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory


METADATA = {'TransactionID', 'day', 'isFraud', 'label_status', 'label_available_day', 'is_new'}
NON_MODEL_COLUMNS = METADATA | {'TransactionDT', 'split', 'uid', 'is_fraud', 'label_source', 'labeled_at'}
LOGGER = logging.getLogger(__name__)
OPTIONAL_FILES = ('reference_scores.csv', 'reference.json', 'snapshot_audit.json', 'feature_builder.pkl',
                  'input_schema.json', 'validation_silver.parquet')


def sha256(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def load_labels(path, as_of_day, *, require_new=False):
    import pandas as pd

    if path.suffix == '.parquet':
        df = pd.read_parquet(path)
        df['TransactionID'] = df.TransactionID.astype('string')
    else:
        df = pd.read_csv(path, dtype={'TransactionID': 'string'})
    required = METADATA if require_new else METADATA - {'is_new'}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f'{path.name} is missing columns: {sorted(missing)}')
    if df.TransactionID.fillna('').str.strip().eq('').any() or df.TransactionID.duplicated().any():
        raise ValueError(f'{path.name} must have unique non-empty TransactionID values')
    for field in ('day', 'label_available_day'):
        df[field] = pd.to_numeric(df[field], errors='raise')
        values = df[field].dropna()
        if not (values.ge(0) & values.mod(1).eq(0)).all():
            raise ValueError(f'{path.name}: {field} must contain nonnegative integer days')
    if df.day.isna().any() or not df.label_status.isin(['confirmed', 'pending']).all():
        raise ValueError(f'{path.name} requires transaction days and confirmed/pending status')
    confirmed = df.label_status.eq('confirmed')
    valid_label = df.isFraud.isin([0, 1]) & df.label_available_day.ge(df.day)
    if not valid_label[confirmed].all():
        raise ValueError(f'{path.name}: confirmed rows need a binary label and valid availability day')
    if require_new and not df.is_new.isin([0, 1]).all():
        raise ValueError(f'{path.name}: is_new must contain 0 or 1')
    mature = confirmed & df.label_available_day.le(as_of_day)
    ready = df.loc[mature].copy()
    ready.attrs['audit'] = {
        'input_rows': len(df), 'input_day_range': [int(df.day.min()), int(df.day.max())] if len(df) else None,
        'duplicate_transaction_ids': 0, 'excluded_pending': int((~confirmed).sum()),
        'excluded_after_cutoff': int((confirmed & ~mature).sum()),
        'normal': int(ready.isFraud.eq(0).sum()), 'fraud': int(ready.isFraud.eq(1).sum()),
        'used_day_range': [int(ready.day.min()), int(ready.day.max())] if len(ready) else None,
    }
    return ready


def load_features(path):
    names = json.loads(path.read_text(encoding='utf-8-sig'))
    if (not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names)
            or len(set(names)) != len(names) or NON_MODEL_COLUMNS.intersection(names)):
        raise ValueError('feature_list.json must contain unique feature names without label or metadata columns')
    return names


def snapshot_paths(snapshot):
    ext = 'parquet' if (snapshot / 'train.parquet').exists() else 'csv'
    required = (f'train.{ext}', f'validation.{ext}', 'feature_list.json')
    optional = (*OPTIONAL_FILES, f'calibration.{ext}')
    paths = {name: snapshot / name for name in required}
    paths.update({name: snapshot / name for name in optional if (snapshot / name).exists()})
    return paths, ext


def training_shortages(counts, min_new_labels, min_train_fraud):
    return {'new_confirmed': max(0, min_new_labels - counts['new_confirmed']),
            'train_fraud': max(0, min_train_fraud - counts['train_fraud'])}


def prepare_inputs(snapshot, as_of_day, min_new_labels, min_train_fraud):
    if type(as_of_day) is not int or as_of_day < 0 or min_new_labels < 1 or min_train_fraud < 1:
        raise ValueError('as_of_day must be a nonnegative integer and label minimums must be positive')
    snapshot = Path(snapshot)
    paths, ext = snapshot_paths(snapshot)
    fingerprint = {name: sha256(path) for name, path in paths.items()}
    train = load_labels(paths[f'train.{ext}'], as_of_day, require_new=True)
    new = train.loc[train.is_new.eq(1)]
    counts = {'new_confirmed': len(new), 'new_fraud': int(new.isFraud.eq(1).sum()),
              'train_rows': len(train), 'train_fraud': int(train.isFraud.eq(1).sum())}
    summary = {'as_of_day': as_of_day, 'input_sha256': fingerprint, 'counts': counts,
               'audit': {'train': train.attrs['audit']},
               'min_new_labels': min_new_labels, 'min_train_fraud': min_train_fraud}
    if 'snapshot_audit.json' in paths:
        source = json.loads(paths['snapshot_audit.json'].read_text(encoding='utf-8-sig'))
        if source.get('profile') == 'team_gold' and source['as_of_day'] != as_of_day:
            raise ValueError('The team snapshot was fitted at a different label cutoff')
        summary['audit']['source'] = source
    if any(training_shortages(counts, min_new_labels, min_train_fraud).values()):
        return {**summary, 'status': 'skipped_insufficient_labels'}, None

    validation = load_labels(paths[f'validation.{ext}'], as_of_day)
    calibration_path = paths.get(f'calibration.{ext}')
    calibration = load_labels(calibration_path, as_of_day) if calibration_path else None
    splits = [('train', train), ('validation', validation)]
    if calibration is not None:
        splits.insert(1, ('calibration', calibration))
    names = load_features(paths['feature_list.json'])
    seen = set()
    prior_end = -1
    for split, frame in splits:
        if seen.intersection(frame.TransactionID):
            raise ValueError('Splits contain the same transaction IDs')
        seen.update(frame.TransactionID)
        if frame.isFraud.nunique() != 2:
            raise ValueError(f'{split} must include mature labels of both classes')
        if frame.day.min() <= prior_end:
            raise ValueError(f'{split.title()} must be later than all preceding transactions')
        prior_end = frame.day.max()
        missing = set(names) - set(frame.columns)
        if missing:
            raise ValueError(f'Snapshot missing model features: {sorted(missing)}')
        frame[names] = frame[names].replace([float('inf'), float('-inf')], float('nan'))
        summary['audit'][split] = {**frame.attrs['audit'], 'feature_null_counts':
                                  {name: int(count) for name, count in frame[names].isna().sum().items() if count}}
    summary['counts']['validation_rows'] = len(validation)
    summary['counts']['validation_fraud'] = int(validation.isFraud.eq(1).sum())
    # Feedback 12-21 item 10: a handful of evaluation frauds cannot show that recall is maintained.
    # 200 frauds keep the standard error of a ~40% recall near 3.5%p; the fixed backtest has 2,209.
    min_evaluation_fraud = int(os.getenv('FRAUDOPS_MIN_EVALUATION_FRAUD', '200'))
    summary['min_evaluation_fraud'] = min_evaluation_fraud
    if summary['counts']['validation_fraud'] < min_evaluation_fraud:
        summary['missing'] = {'evaluation_fraud': min_evaluation_fraud - summary['counts']['validation_fraud']}
        return {**summary, 'status': 'skipped_insufficient_evaluation_labels'}, None
    return {**summary, 'status': 'ready'}, (train, validation, names, calibration)


def make_network(width):
    from torch import nn

    return nn.Sequential(nn.Linear(width, 32), nn.ReLU(), nn.Linear(32, 16), nn.ReLU(), nn.Linear(16, 1))


def score(network, transformed):
    import torch

    network.eval()
    with torch.inference_mode():
        return network(torch.from_numpy(transformed)).squeeze(1).sigmoid().numpy()


def predict_candidate(bundle, features):
    """Load a trusted local bundle and return one risk score per row."""
    import joblib
    import numpy as np
    import torch

    bundle = Path(bundle)
    names = load_features(bundle / 'feature_list.json')
    preprocessor = joblib.load(bundle / 'preprocessor.joblib')
    values = features.loc[:, names].replace([np.inf, -np.inf], np.nan)
    values = preprocessor.transform(values).astype(np.float32)
    network = make_network(values.shape[1])
    network.load_state_dict(torch.load(bundle / 'weights.pt', map_location='cpu', weights_only=True))
    return score(network, values)


def fit_candidate(data, bundle, score_policy=None):
    import joblib
    import numpy as np
    import torch
    from sklearn.impute import SimpleImputer
    from fraudops_retraining_evaluation import evaluate, pick_threshold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from torch import nn

    train, val, names, calibration = data
    prep = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler())
    x_train = prep.fit_transform(train[names]).astype(np.float32)
    x_val = prep.transform(val[names]).astype(np.float32)
    y_train = train.isFraud.to_numpy(dtype=np.float32)
    y_val = val.isFraud.to_numpy(dtype=np.int8)
    torch.manual_seed(42)
    network = make_network(x_train.shape[1])
    optimizer = torch.optim.Adam(network.parameters(), lr=0.002)
    loss_fn = nn.BCEWithLogitsLoss()
    x, y = torch.from_numpy(x_train), torch.from_numpy(y_train)
    network.train()
    for _ in range(10):
        for batch in torch.randperm(len(y)).split(4096):
            optimizer.zero_grad(set_to_none=True)
            loss_fn(network(x[batch]).squeeze(1), y[batch]).backward()
            optimizer.step()

    scores = score(network, x_val)
    if calibration is None:
        threshold = pick_threshold(y_val, scores)
    else:
        x_calibration = prep.transform(calibration[names]).astype(np.float32)
        threshold = pick_threshold(calibration.isFraud, score(network, x_calibration))
    joblib.dump(prep, bundle / 'preprocessor.joblib')
    torch.save(network.state_dict(), bundle / 'weights.pt')
    (bundle / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
    np.testing.assert_allclose(predict_candidate(bundle, val[names]), scores, rtol=0, atol=1e-7)
    metrics = evaluate(y_val, scores, threshold, score_policy)
    return {**metrics, 'ap': metrics['pr_auc'], 'round_trip_verified': True,
            'threshold_source': 'calibration' if calibration is not None else 'evaluation_diagnostic'}


def run_candidate(snapshot, output, as_of_day, *, min_new_labels=10_000, min_new_fraud=300,
                  ml_source=None, candidate_model=None, score_policy=None):
    """Train and compare one run. score_policy is the policy fixed when the run started; a direct
    call without one reads it now (database, or the default points without a database)."""
    from fraudops_retraining_policy import resolve_policy

    score_policy = score_policy or resolve_policy()
    output = Path(output)
    snapshot = Path(snapshot)
    audit_path = snapshot / 'snapshot_audit.json'
    team_gold = (audit_path.is_file() and
                 json.loads(audit_path.read_text(encoding='utf-8-sig')).get('profile') == 'team_gold')
    kind = candidate_model or ('lightgbm' if team_gold else 'legacy_pytorch')
    if kind == 'both' and not team_gold:
        raise ValueError('Two-candidate comparison requires a team Gold snapshot')
    ml_configured = False
    if team_gold and (ml_source or os.getenv('FRAUDOPS_ML_SOURCE')):
        from fraudops_retraining_team import use_ml_source

        use_ml_source(ml_source or os.environ['FRAUDOPS_ML_SOURCE'])
        from config import RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS

        if (min_new_labels, min_new_fraud) != (10000, 300):
            raise ValueError('Use team configuration for Gold retraining minimums')
        min_new_labels, min_new_fraud = RETRAIN_MIN_NEW_LABELS, RETRAIN_MIN_NEW_FRAUD
        ml_configured = True
    # The existing min_new_fraud keyword supplies the training-set fraud threshold.
    summary, inputs = prepare_inputs(snapshot, as_of_day, min_new_labels, min_new_fraud)
    summary['candidate_model'] = kind
    summary['score_policy'] = score_policy
    report = output / 'result.json'
    if output.exists():
        existing = json.loads(report.read_text(encoding='utf-8'))
        if any(existing.get(key) != summary[key] for key in (
            'as_of_day', 'input_sha256', 'min_new_labels', 'min_train_fraud', 'candidate_model', 'score_policy'
        )):
            raise ValueError('Existing run has different inputs; use a new output path')
        return existing

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='candidate-', dir=output.parent) as staging:
        bundle = Path(staging)
        if inputs is not None:
            if team_gold:
                if not ml_configured:
                    raise ValueError('Team Gold training requires FRAUDOPS_ML_SOURCE or --ml-source')
                from fraudops_retraining_team import fit_candidate_group, fit_team_candidate

                if kind == 'both':
                    summary.update(fit_candidate_group(snapshot, inputs, bundle, as_of_day, summary, score_policy))
                else:
                    summary.update(fit_team_candidate(snapshot, inputs, bundle, as_of_day, kind, score_policy))
            else:
                if kind != 'legacy_pytorch':
                    raise ValueError('Select a team Gold snapshot to use a team candidate algorithm')
                from fraudops_retraining_evaluation import compare_reference

                summary['metrics'] = fit_candidate(inputs, bundle, score_policy)
                summary['comparison'] = compare_reference(snapshot, inputs[1], summary['metrics'],
                                                          inputs[3] is not None, as_of_day, score_policy)
            summary['status'] = 'candidate_ready'
        current_files, _ = snapshot_paths(snapshot)
        if current_files.keys() != summary['input_sha256'].keys() or any(
            sha256(snapshot / name) != digest for name, digest in summary['input_sha256'].items()
        ):
            raise ValueError('The input snapshot changed during the candidate run')
        (bundle / 'result.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        bundle.rename(output)
    LOGGER.info('status=%s as_of_day=%s score_policy=%s counts=%s audit=%s comparison_status=%s',
                summary['status'], as_of_day, score_policy['policy_version'], summary['counts'],
                {split: {k: v for k, v in audit.items() if k != 'feature_null_counts'}
                 for split, audit in summary['audit'].items()},
                summary.get('comparison', {}).get('status'))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--as-of-day', type=int, required=True)
    parser.add_argument('--ml-source', type=Path)
    parser.add_argument('--candidate-model', choices=('lightgbm', 'xgboost', 'pytorch_mlp', 'both'))
    from fraudops_retraining_policy import policy_arguments, policy_from_arguments

    policy_arguments(parser)
    args = parser.parse_args()
    print(json.dumps(run_candidate(args.snapshot, args.output, args.as_of_day, ml_source=args.ml_source,
                                   candidate_model=args.candidate_model,
                                   score_policy=policy_from_arguments(args)), indent=2))


if __name__ == '__main__':
    main()
