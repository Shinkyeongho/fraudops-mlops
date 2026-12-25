"""Export a read-only MySQL snapshot and score it with a fixed reference model."""

import argparse
from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
import pickle
import sys
from tempfile import TemporaryDirectory

import pandas as pd

from fraudops_retraining_candidate import load_features, load_labels, sha256
from fraudops_retraining_evaluation import checked_scores, pick_threshold


def query_transactions(connection, start, stop, cutoff):
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION time_zone = '+00:00'")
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
    import pymysql

    destination = args.snapshot
    if destination.exists():
        raise FileExistsError(destination)
    start, train, calibration, evaluation, as_of = args.days
    origin = datetime.combine(args.origin, time())
    connection = pymysql.connect(
        host=os.environ['FRAUDOPS_DB_HOST'], port=int(os.getenv('FRAUDOPS_DB_PORT', '3306')),
        user=os.environ['FRAUDOPS_DB_USER'], password=os.environ['FRAUDOPS_DB_PASSWORD'],
        database=os.getenv('FRAUDOPS_DB_NAME', 'fraudops'), charset='utf8mb4', connect_timeout=10,
    )
    with connection:
        rows = query_transactions(connection, origin + timedelta(days=start),
                                  origin + timedelta(days=evaluation + 1), origin + timedelta(days=as_of + 1))
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Only deserialize a trusted FeatureBuilder artifact received from the model team.
    sys.path.insert(0, str(args.ml_source.resolve()))
    with args.feature_builder.open('rb') as source:
        builder = pickle.load(source)
    return write_snapshot(rows, builder, destination, origin=args.origin, days=args.days,
                          new_after=args.new_after, sources=set(args.source))


def score_reference(args):
    snapshot = args.snapshot
    reference_meta = snapshot / 'reference.json'
    reference_scores = snapshot / 'reference_scores.csv'
    if reference_meta.exists() or reference_scores.exists():
        raise FileExistsError('Reference already present. Prepare a new snapshot.')
    names = load_features(snapshot / 'feature_list.json')
    validation_path = snapshot / 'validation.csv'
    validation = load_labels(validation_path, args.as_of_day)
    if args.mlflow_version is None:
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        training = load_labels(snapshot / 'train.csv', args.as_of_day, require_new=True)
        calibration = load_labels(snapshot / 'calibration.csv', args.as_of_day)
        model = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(),
                              LogisticRegression(max_iter=300))
        model.fit(training[names].replace([float('inf'), float('-inf')], float('nan')), training.isFraud)
        if model[-1].n_iter_.max() >= model[-1].max_iter:
            raise ValueError('Offline baseline did not converge')
        threshold = pick_threshold(calibration.isFraud, model.predict_proba(calibration[names])[:, 1])
        meta = {'kind': 'offline_baseline', 'model_version': 'offline-logistic', 'threshold': threshold}
    else:
        import mlflow
        import mlflow.lightgbm

        if args.threshold is None or args.mlflow_version < 1:
            raise ValueError('Provide the positive deployed model version and its fixed threshold')
        mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
        version = str(args.mlflow_version)
        model = mlflow.lightgbm.load_model(f'models:/fraud-model/{version}')
        if list(model.feature_name_) != names:
            raise ValueError('Snapshot feature names and order differ from the reference model')
        meta = {'kind': 'mlflow_lightgbm', 'model_version': version, 'threshold': args.threshold}
    checked_scores([meta['threshold']])
    scores = checked_scores(model.predict_proba(validation[names])[:, 1])
    meta.update({'validation_sha256': sha256(validation_path), 'as_of_day': args.as_of_day})
    pd.DataFrame({'TransactionID': validation.TransactionID, 'risk_score': scores}).to_csv(reference_scores, index=False)
    reference_meta.write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return {**meta, 'scored_rows': len(scores)}


def score_team_v1(args):
    from fraudops_retraining_team import score_registered_reference, use_ml_source

    use_ml_source(args.ml_source)
    return score_registered_reference(args.snapshot, args.as_of_day, str(args.mlflow_version), args.artifacts_root,
                                      model_uri=args.model_uri)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    export = commands.add_parser('export-mysql')
    export.add_argument('snapshot', type=Path)
    export.add_argument('--origin', type=date.fromisoformat, required=True)
    export.add_argument('--days', nargs=5, type=int, required=True,
                        metavar=('TRAIN_START', 'TRAIN_END', 'CALIBRATION_END', 'EVALUATION_END', 'AS_OF'))
    export.add_argument('--new-after', type=int, required=True)
    export.add_argument('--source', action='append', required=True)
    export.add_argument('--feature-builder', type=Path, required=True)
    export.add_argument('--ml-source', type=Path, required=True)
    export.set_defaults(run=export_mysql)
    reference = commands.add_parser('score-reference')
    reference.add_argument('snapshot', type=Path)
    reference.add_argument('--as-of-day', type=int, required=True)
    reference.add_argument('--mlflow-version', type=int)
    reference.add_argument('--threshold', type=float)
    reference.set_defaults(run=score_reference)
    team_reference = commands.add_parser('score-team-v1')
    team_reference.add_argument('snapshot', type=Path)
    team_reference.add_argument('--as-of-day', type=int, required=True)
    team_reference.add_argument('--mlflow-version', type=int, default=1)
    team_reference.add_argument('--artifacts-root', type=Path, required=True)
    team_reference.add_argument('--model-uri', help='Optional MLflow model directory from a trusted v1 bundle')
    team_reference.add_argument('--ml-source', type=Path, required=True)
    team_reference.set_defaults(run=score_team_v1)
    args = parser.parse_args()
    print(json.dumps(args.run(args), indent=2))


if __name__ == '__main__':
    main()
