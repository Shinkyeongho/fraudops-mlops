"""Make a reproducible IEEE-CIS snapshot with simulated delayed labels."""

import argparse
import json
from pathlib import Path
import pickle
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pandas as pd

from fraudops_pipeline.core.files import sha256
from fraudops_retraining_candidate import NON_MODEL_COLUMNS
from fraudops_retraining_team import use_ml_source


def write_team_gold(silver, output, *, days, as_of_day, previous_cutoff, maturity_days, source_hash,
                    file_format='csv', availability_days=None, partition_days=None):
    from preprocessing.features import FeatureBuilder

    start, train_end, calibration_end, evaluation_end = days
    if not (0 <= start <= train_end < calibration_end < evaluation_end and -1 <= previous_cutoff <= as_of_day):
        raise ValueError('Expected ordered split boundaries and a previous cutoff no later than as-of day')
    transaction_days = silver.day if partition_days is None else partition_days
    available = transaction_days + maturity_days if availability_days is None else availability_days
    in_scope = transaction_days.between(start, evaluation_end)
    if not in_scope.any():
        raise ValueError('No transactions in the requested days')
    if silver.TransactionID.isna().any() or silver.TransactionID.duplicated().any():
        raise ValueError('Source must have unique non-empty TransactionID values')
    mature = silver.label_status.eq('confirmed') & silver.isFraud.isin([0, 1]) & available.le(as_of_day)
    training = mature & transaction_days.between(start, train_end)
    # FeatureBuilder uses day internally to derive an identity key, then drops it from Gold.
    excluded = list(NON_MODEL_COLUMNS - {'day'})
    serving_excluded = list(NON_MODEL_COLUMNS - {'TransactionID', 'TransactionDT', 'day'})
    builder = FeatureBuilder().fit(silver.loc[training].drop(columns=excluded, errors='ignore')) if training.any() else None
    names = list(builder.feature_names) if builder else []
    if NON_MODEL_COLUMNS.intersection(names):
        raise ValueError('FeatureBuilder exposed a label or management field as a Gold feature')

    audit = {'profile': 'team_gold', 'source_zip_sha256': source_hash, 'as_of_day': as_of_day,
             'previous_label_cutoff_day': previous_cutoff, 'simulated_label_delay_days': maturity_days,
             'feature_count': len(names), 'snapshot_format': file_format, 'splits': {}}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='team-gold-', dir=output.parent) as directory:
        staging = Path(directory)
        for name, left, right in (('train', start, train_end), ('calibration', train_end + 1, calibration_end),
                                  ('validation', calibration_end + 1, evaluation_end)):
            scope = transaction_days.between(left, right)
            rows = silver.loc[scope & mature]
            gold = builder.transform(rows.drop(columns=excluded, errors='ignore')) if builder and len(rows) else pd.DataFrame(
                index=rows.index, columns=names)
            if list(gold.columns) != names:
                raise ValueError(f'{name} Gold feature order differs from the fitted feature contract')
            snapshot = gold.assign(TransactionID=rows.TransactionID, day=transaction_days.loc[rows.index], isFraud=rows.isFraud,
                                   label_status=rows.label_status, label_available_day=available.loc[rows.index],
                                   is_new=available.loc[rows.index].gt(previous_cutoff).astype(int))
            if file_format == 'parquet':
                snapshot.to_parquet(staging / f'{name}.parquet', index=False)
            else:
                snapshot.to_csv(staging / f'{name}.csv', index=False)
            audit['splits'][name] = {'days': [left, right], 'transactions': int(scope.sum()), 'eligible': len(rows),
                                     'excluded_not_confirmed_at_cutoff': int((scope & ~mature).sum())}
            if name == 'validation' and file_format == 'parquet':
                serving = rows.drop(columns=serving_excluded, errors='ignore')
                serving.to_parquet(staging / 'validation_silver.parquet', index=False)
                schema = {column: str(dtype) for column, dtype in serving.dtypes.items()}
                (staging / 'input_schema.json').write_text(json.dumps(schema), encoding='utf-8')
        if builder:
            with (staging / 'feature_builder.pkl').open('wb') as artifact:
                pickle.dump(builder, artifact)
        (staging / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
        (staging / 'snapshot_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
        staging.rename(output)
    return audit


def build_team_demo(source, output, *, days, as_of_day, previous_cutoff, file_format='csv'):
    from config import DAY, LABEL_MATURITY_DAYS
    from preprocessing.silver import build

    with ZipFile(source) as archive:
        with archive.open('train_transaction.csv') as raw_transactions:
            transactions = pd.read_csv(raw_transactions, low_memory=False)
        with archive.open('train_identity.csv') as identity:
            identities = pd.read_csv(identity, low_memory=False)
    # Infer types across the full file as in the team benchmark before slicing a window.
    transactions = transactions.loc[(transactions.TransactionDT // DAY).between(days[0], days[-1])]
    identities = identities.loc[identities.TransactionID.isin(transactions.TransactionID)]
    silver = build(transactions, identities)
    return write_team_gold(silver, output, days=days, as_of_day=as_of_day, previous_cutoff=previous_cutoff,
                           maturity_days=LABEL_MATURITY_DAYS, source_hash=sha256(source), file_format=file_format)


def build_demo(source, output):
    names = ['TransactionAmt', 'C1', 'C2', 'C5', 'C6', 'dist1']
    with ZipFile(source) as archive, archive.open('train_transaction.csv') as transactions:
        frame = pd.read_csv(transactions, usecols=['TransactionID', 'TransactionDT', 'isFraud', *names])
    day = frame.pop('TransactionDT') // 86_400
    demo = frame.assign(day=day, label_available_day=day + 120, label_status='confirmed', is_new=day.gt(30).astype(int))
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='demo-', dir=output.parent) as directory:
        staging = Path(directory)
        for name, left, right in (('train', 1, 45), ('calibration', 46, 53), ('validation', 54, 63)):
            demo[demo.day.between(left, right)].to_csv(staging / f'{name}.csv', index=False)
        (staging / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
        audit = {'source': 'IEEE-CIS train_transaction.csv', 'source_zip_sha256': sha256(source),
                 'simulated_label_delay_days': 120, 'age_unit': 'TransactionDT // 86400',
                 'new_training_transactions_after_day': 30, 'joined_to_mysql': False}
        (staging / 'snapshot_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
        staging.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--team-ml-source', type=Path, help='Use team Gold features from this ml directory')
    parser.add_argument('--days', nargs=4, type=int, metavar=('START', 'TRAIN_END', 'CHOOSE_END', 'EVAL_END'))
    parser.add_argument('--as-of-day', type=int)
    parser.add_argument('--previous-label-cutoff', type=int)
    parser.add_argument('--format', choices=('csv', 'parquet'), default='csv')
    args = parser.parse_args()
    if args.team_ml_source is None:
        if args.format != 'csv' or any(value is not None for value in (args.days, args.as_of_day, args.previous_label_cutoff)):
            parser.error('Team cutoff and split flags require --team-ml-source')
        build_demo(args.zip, args.output)
    else:
        if any(value is None for value in (args.days, args.as_of_day, args.previous_label_cutoff)):
            parser.error('Team Gold requires explicit --days, --as-of-day and --previous-label-cutoff')
        use_ml_source(args.team_ml_source)
        audit = build_team_demo(args.zip, args.output, days=args.days, as_of_day=args.as_of_day,
                                previous_cutoff=args.previous_label_cutoff, file_format=args.format)
        print(json.dumps(audit, indent=2))
