"""Prepared snapshots: time-ordered train/calibration/validation tables and their checks."""

import os
from pathlib import Path

from fraudops_pipeline.core.files import read_json, sha256
from fraudops_pipeline.rules.settings import MIN_NEW_LABELS, MIN_TRAIN_FRAUD, min_evaluation_fraud
from fraudops_pipeline.rules.team_ml import team_minimums, use_ml_source

METADATA = {'TransactionID', 'day', 'isFraud', 'label_status', 'label_available_day', 'is_new'}
NON_MODEL_COLUMNS = METADATA | {'TransactionDT', 'split', 'uid', 'is_fraud', 'label_source', 'labeled_at'}
OPTIONAL_FILES = ('reference_scores.csv', 'reference.json', 'snapshot_audit.json', 'feature_builder.pkl',
                  'input_schema.json', 'validation_silver.parquet')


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
    names = read_json(path)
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


def is_team_gold(snapshot):
    """True for snapshots built with the team FeatureBuilder, which the operating candidates need."""
    audit_path = snapshot / 'snapshot_audit.json'
    return audit_path.is_file() and read_json(audit_path).get('profile') == 'team_gold'


def training_minimums(snapshot: Path) -> tuple[int, int]:
    """The team's minimums for a team Gold snapshot when ml/ is configured, otherwise the defaults."""
    ml_source = os.getenv('FRAUDOPS_ML_SOURCE')
    if not (is_team_gold(snapshot) and ml_source):
        return MIN_NEW_LABELS, MIN_TRAIN_FRAUD
    use_ml_source(ml_source)
    return team_minimums()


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
        source = read_json(paths['snapshot_audit.json'])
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
    required_fraud = min_evaluation_fraud()
    summary['min_evaluation_fraud'] = required_fraud
    if summary['counts']['validation_fraud'] < required_fraud:
        summary['missing'] = {'evaluation_fraud': required_fraud - summary['counts']['validation_fraud']}
        return {**summary, 'status': 'skipped_insufficient_evaluation_labels'}, None
    return {**summary, 'status': 'ready'}, (train, validation, names, calibration)
