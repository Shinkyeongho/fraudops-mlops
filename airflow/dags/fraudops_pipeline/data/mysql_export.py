"""Export a snapshot from MySQL with day-based periods (command line only)."""

from datetime import datetime, time, timedelta
import json
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory

import pandas as pd

from fraudops_pipeline.core.database import use_utc
from fraudops_pipeline.rules.settings import database_connection


def query_transactions(connection, start, stop, cutoff):
    with connection.cursor() as cursor:
        use_utc(cursor)
        cursor.execute(
            """
            SELECT t.transaction_id, t.source_dataset, t.source_transaction_id,
                   t.amount, t.model_features, t.created_at,
                   l.is_fraud, l.label_source, l.labeled_at
            FROM transactions AS t
            LEFT JOIN fraud_labels AS l
              ON l.transaction_id = t.transaction_id AND l.labeled_at < %s
            WHERE t.created_at >= %s AND t.created_at < %s
            ORDER BY t.created_at, t.transaction_id
            """,
            (cutoff, start, stop),
        )
        return pd.DataFrame(cursor.fetchall(), columns=[column[0] for column in cursor.description])


def write_snapshot(rows, builder, destination, *, origin, days, new_after, sources):
    training_start, training_end, calibration_end, evaluation_end, as_of = days
    if not (0 <= training_start <= training_end < calibration_end < evaluation_end <= as_of):
        raise ValueError('Specify disjoint chronological split boundaries and a later as-of day')
    if not -1 <= new_after < as_of or not sources:
        raise ValueError('Specify a prior label cutoff and a nonempty trusted label-source allowlist')
    if rows.empty:
        raise ValueError('The DB returned no transactions in the requested date range')
    transaction_day = (pd.to_datetime(rows.created_at).dt.normalize() - pd.Timestamp(origin)).dt.days
    label_day = (pd.to_datetime(rows.labeled_at).dt.normalize() - pd.Timestamp(origin)).dt.days
    source_ids = rows.dropna(subset=['source_dataset', 'source_transaction_id'])
    duplicate_services = int(rows.transaction_id.duplicated().sum())
    duplicate_sources = int(source_ids.duplicated(['source_dataset', 'source_transaction_id']).sum())
    if duplicate_services or duplicate_sources:
        raise ValueError(f'Duplicate transactions: service={duplicate_services}, source={duplicate_sources}')
    confirmed = (rows.label_source.isin(sources) & rows.is_fraud.isin([0, 1]) &
                 label_day.ge(transaction_day) & label_day.le(as_of))
    has_features = rows.model_features.notna()
    audit = {
        'origin_utc': origin.isoformat(), 'requested_days': list(days), 'new_labels_after_day': new_after,
        'input_rows': len(rows), 'unmatched_or_not_available_by_cutoff': int(rows.labeled_at.isna().sum()),
        'excluded_untrusted_or_invalid_label': int((rows.labeled_at.notna() & ~confirmed).sum()),
        'excluded_confirmed_without_model_features': int((confirmed & ~has_features).sum()),
        'duplicate_transaction_ids': duplicate_services, 'duplicate_source_transactions': duplicate_sources,
        'split_counts': {},
    }
    with TemporaryDirectory(prefix='snapshot-', dir=destination.parent) as staging:
        scratch = Path(staging)
        used = confirmed & has_features
        records = []
        for row in rows.loc[used, ['amount', 'model_features']].itertuples(index=False):
            values = json.loads(row.model_features)
            if not isinstance(values, dict) or any(key in values for key in ('isFraud', 'is_fraud')):
                raise ValueError('Stored model_features must be a Silver JSON object without a label')
            records.append({**values, 'TransactionAmt': float(row.amount)})
        names = list(builder.feature_names)
        if set(names).intersection({'TransactionID', 'day', 'isFraud', 'label_status', 'label_available_day', 'is_new'}):
            raise ValueError('The feature builder exposes reserved metadata columns')
        if records:
            features = builder.transform(pd.DataFrame(records, index=rows.index[used]))
            if list(features.columns) != names:
                raise ValueError('Feature builder output differs from its feature contract')
        else:
            features = pd.DataFrame(index=rows.index[used], columns=names)
        result = features.assign(TransactionID=rows.transaction_id, day=transaction_day,
                                 label_available_day=label_day, isFraud=rows.is_fraud,
                                 label_status='confirmed', is_new=label_day.gt(new_after).astype(int))
        for name, left, right in (('train', training_start, training_end),
                                  ('calibration', training_end + 1, calibration_end),
                                  ('validation', calibration_end + 1, evaluation_end)):
            batch = result[result.day.between(left, right)]
            audit['split_counts'][name] = {
                'requested_days': [left, right], 'transactions': int(transaction_day.between(left, right).sum()),
                'eligible': len(batch), 'normal': int(batch.isFraud.eq(0).sum()),
                'fraud': int(batch.isFraud.eq(1).sum()),
            }
            batch.to_csv(scratch / f'{name}.csv', index=False)
        (scratch / 'feature_list.json').write_text(json.dumps(names), encoding='utf-8')
        (scratch / 'snapshot_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
        scratch.rename(destination)
    return audit


def export_mysql(args):
    destination = args.snapshot
    if destination.exists():
        raise FileExistsError(destination)
    start, train, calibration, evaluation, as_of = args.days
    origin = datetime.combine(args.origin, time())
    with database_connection(read_timeout=None) as connection:
        rows = query_transactions(connection, origin + timedelta(days=start),
                                  origin + timedelta(days=evaluation + 1), origin + timedelta(days=as_of + 1))
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Only deserialize a trusted FeatureBuilder artifact received from the model team.
    sys.path.insert(0, str(args.ml_source.resolve()))
    with args.feature_builder.open('rb') as source:
        builder = pickle.load(source)
    return write_snapshot(rows, builder, destination, origin=args.origin, days=args.days,
                          new_after=args.new_after, sources=set(args.source))
