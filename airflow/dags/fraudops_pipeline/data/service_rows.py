"""Read service transactions, decide which ones may be used and build the snapshot of a request."""

import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from fraudops_pipeline.core.database import use_utc
from fraudops_pipeline.core.files import read_json
from fraudops_pipeline.core.times import naive_utc, utc
from fraudops_pipeline.data.gold_snapshot import write_team_gold
from fraudops_pipeline.rules.service_request import validate_request
from fraudops_pipeline.rules.settings import database_connection

# A stored input that carries its own answer would leak it into training.
LABEL_FIELDS = {'isFraud', 'is_fraud', 'label_status', 'labeled_at'}


def query_service_rows(settings, ids):
    """All transactions of the data periods, plus the selected ones wherever they are."""
    with database_connection(read_timeout=60) as connection:
        with connection.cursor() as cursor:
            use_utc(cursor)
            # Read selected rows outside the training range too, so exclusion is explicit.
            placeholders = ','.join(['%s'] * len(ids))
            cursor.execute(f'''SELECT t.transaction_id, t.source_dataset, t.source_transaction_id,
                t.amount, t.model_features, t.created_at,
                l.is_fraud, l.label_source, l.labeled_at
                FROM transactions t LEFT JOIN fraud_labels l ON l.transaction_id=t.transaction_id
                WHERE (t.created_at >= %s AND t.created_at < %s)
                   OR t.transaction_id IN ({placeholders})
                ORDER BY t.created_at,t.transaction_id''',
                (naive_utc(utc(settings['train_start'])),
                 naive_utc(utc(settings['evaluation_end'])), *ids))
            return pd.DataFrame(cursor.fetchall(), columns=[c[0] for c in cursor.description])


def input_record(row):
    """The stored serving input with the transaction's own amount, or None when it cannot be used."""
    try:
        record = json.loads(row.model_features) if isinstance(row.model_features, str) else row.model_features
        if not isinstance(record, dict) or LABEL_FIELDS.intersection(record):
            return None
        amount = float(row.amount)
        values = [amount, float(record['TransactionDT']), float(record['card1'])]
        if not all(math.isfinite(v) for v in values) or amount < 0:
            return None
        if 'TransactionAmt' in record and not math.isclose(float(record['TransactionAmt']), amount,
                                                           rel_tol=1e-7, abs_tol=1e-6):
            return None
        return {**record, 'TransactionAmt': amount}
    except (KeyError, ValueError, TypeError, OverflowError):
        return None


def assess_rows(rows, request, settings):
    """Give every row the first reason that excludes it; return the selection report, counts and usable rows."""
    _, times = validate_request(request, settings)
    rows = rows.copy()
    if rows.transaction_id.isna().any() or rows.transaction_id.duplicated().any():
        raise ValueError('DB rows require unique service transaction IDs')
    created = pd.to_datetime(rows.created_at, utc=True)
    labeled = pd.to_datetime(rows.labeled_at, utc=True)
    reasons = pd.Series('', index=rows.index)

    def exclude(mask, reason):
        reasons.loc[mask & reasons.eq('')] = reason

    exclude(rows.is_fraud.isna() | labeled.isna(), 'label_pending')
    exclude(~rows.is_fraud.isin([0, 1]), 'invalid_label')
    exclude(labeled.gt(utc(request['as_of_time'])), 'label_after_cutoff')
    exclude(created.isna() | labeled.lt(created), 'invalid_timestamp')
    exclude(~rows.label_source.isin(settings['label_sources']), 'untrusted_label_source')
    exclude(~(created.ge(times['train_start']) & created.lt(times['evaluation_end'])), 'outside_data_range')
    records = rows.apply(input_record, axis=1) if len(rows) else pd.Series(dtype=object, index=rows.index)
    exclude(records.isna(), 'invalid_or_missing_input')
    source_present = rows.source_dataset.notna() & rows.source_transaction_id.notna()
    # Stable preference for the earliest service copy of a source transaction.
    order = rows.loc[source_present].assign(_created=created).sort_values(['_created', 'transaction_id'])
    duplicates = order.duplicated(['source_dataset', 'source_transaction_id'])
    exclude(rows.index.isin(order.index[duplicates]), 'duplicate_source_transaction')
    in_train = created.ge(times['train_start']) & created.lt(times['train_end'])
    eligible = reasons.eq('')
    training = eligible & in_train
    new = training & labeled.gt(times['new_after'])
    fraud = rows.is_fraud.eq(1)
    counts = {'new_confirmed': int(new.sum()), 'new_fraud': int((new & fraud).sum()),
              'train_rows': int(training.sum()), 'train_fraud': int((training & fraud).sum())}
    included, excluded = [], []
    index = rows.set_index('transaction_id').index
    positions = dict(zip(index, rows.index))
    for value in request['selected_transaction_ids']:
        position = positions.get(value)
        reason = 'transaction_not_found' if position is None else reasons.loc[position]
        if position is not None and not reason and not in_train.loc[position]:
            reason = 'held_out_transaction'
        if reason:
            excluded.append({'transaction_id': value, 'reason': reason})
        else:
            included.append(value)
    selection = {'included_transaction_ids': included, 'excluded_transactions': excluded,
                 'selected_count': len(request['selected_transaction_ids'])}
    return selection, counts, rows.loc[eligible], records.loc[eligible]


def prepare_service_snapshot(rows, records, settings, request, output, source_hash):
    """Write the team Gold snapshot of a request in one step and return its as-of day."""
    with TemporaryDirectory(prefix='service-gold-', dir=output.parent) as staging:
        prepared = Path(staging) / 'snapshot'
        as_of = _write_service_snapshot(rows, records, settings, request, prepared, source_hash)
        prepared.rename(output)
    return as_of


def serving_inputs(records):
    """Stored inputs converted by the serving code, one row for each record.

    Payments may be stored with or without has_identity, and the serving code fills it in only when no
    record of the batch has it, so the two kinds are converted separately.
    The schema calls text columns 'str'. In pandas 2 that turns a missing value into the text 'None', which
    the model would learn as a category that serving never sends, so text stays as it is stored.
    """
    from serving.predictor import to_frame

    schema = {column: 'object' if dtype == 'str' else dtype
              for column, dtype in read_json(os.environ['FRAUDOPS_INPUT_SCHEMA']).items()}
    groups = records.groupby(records.map(lambda record: 'has_identity' in record))
    frames = [to_frame(group.tolist(), schema).set_axis(group.index) for _, group in groups]
    return pd.concat(frames).loc[records.index]


def _write_service_snapshot(rows, records, settings, request, output, source_hash):
    silver = serving_inputs(records)
    origin = utc(settings['train_start'])
    created = pd.to_datetime(rows.created_at, utc=True)
    labeled = pd.to_datetime(rows.labeled_at, utc=True)
    available_days = ((labeled - origin).dt.total_seconds() // 86400).astype(int)
    # Partition by service created_at, retaining feature time values as stored for serving.
    partition_days = ((created - origin).dt.total_seconds() // 86400).astype(int)
    if 'day' not in silver:
        silver['day'] = (silver.TransactionDT // 86400).astype(int)
    silver['TransactionID'] = rows.transaction_id.astype('string')
    silver['isFraud'] = rows.is_fraud.astype(int)
    silver['label_status'] = 'confirmed'
    # Period ends are exclusive midnights in the settings and inclusive days in a snapshot.
    end_days = [int((utc(settings[k]) - origin).total_seconds() // 86400) - 1
                for k in ('train_end', 'calibration_end', 'evaluation_end')]
    as_of = int((utc(request['as_of_time']) - origin).total_seconds() // 86400)
    audit = write_team_gold(silver, output, days=[0, *end_days], as_of_day=as_of, previous_cutoff=-1,
                            maturity_days=0, source_hash=source_hash, file_format='parquet',
                            availability_days=available_days, partition_days=partition_days)
    # Use exact label timestamps for is_new, including a cutoff inside a calendar day.
    fresh = dict(zip(rows.transaction_id.astype(str), labeled.gt(utc(settings['new_after'])).astype(int)))
    for split in ('train', 'calibration', 'validation'):
        path = output / f'{split}.parquet'
        frame = pd.read_parquet(path)
        frame['is_new'] = frame.TransactionID.astype(str).map(fresh)
        frame.to_parquet(path, index=False)
    audit.update(label_clock='actual_labeled_at', new_labels_after=settings['new_after'],
                 simulated_label_delay_days=None)
    (output / 'snapshot_audit.json').write_text(json.dumps(audit, indent=2), encoding='utf-8')
    return as_of
