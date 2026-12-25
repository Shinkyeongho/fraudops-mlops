"""The service request: its fields, its data periods and the checks that need no data."""

import json
import os

from fraudops_pipeline.core.times import utc


def settings_from_env():
    return {'train_start': os.environ['FRAUDOPS_TRAIN_START'],
            'train_end': os.environ['FRAUDOPS_TRAIN_END'],
            'calibration_end': os.environ['FRAUDOPS_CALIBRATION_END'],
            'evaluation_end': os.environ['FRAUDOPS_EVALUATION_END'],
            'new_after': os.environ['FRAUDOPS_NEW_LABELS_AFTER'],
            'label_sources': json.loads(os.environ['FRAUDOPS_LABEL_SOURCES'])}


def validate_request(payload, settings):
    expected = {'request_id', 'selected_transaction_ids', 'reason', 'as_of_time'}
    if not isinstance(payload, dict) or set(payload) != expected:
        raise ValueError(f'service_request requires exactly {sorted(expected)}')
    request_id = payload['request_id']
    if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
        raise ValueError('request_id must be a nonempty string of at most 128 characters')
    ids = payload['selected_transaction_ids']
    if not isinstance(ids, list) or not ids or any(type(i) is not int or i <= 0 for i in ids):
        raise ValueError('selected_transaction_ids must contain positive integer service IDs')
    if not isinstance(payload['reason'], str) or not payload['reason'].strip():
        raise ValueError('reason must be a nonempty string')
    times = {k: utc(settings[k]) for k in ('train_start', 'train_end', 'calibration_end', 'evaluation_end',
                                           'new_after')}
    cutoff = utc(payload['as_of_time'])
    if not (times['train_start'] < times['train_end'] < times['calibration_end'] < times['evaluation_end'] <= cutoff):
        raise ValueError('Require ordered non-overlapping split boundaries no later than as_of_time')
    if times['new_after'] > cutoff:
        raise ValueError('new_after must not be later than as_of_time')
    if any(t != t.normalize() for k, t in times.items() if k != 'new_after'):
        raise ValueError('Split boundaries must be UTC midnight; intervals are left-closed, right-open')
    sources = settings['label_sources']
    if not isinstance(sources, list) or not sources or any(not isinstance(s, str) or not s for s in sources):
        raise ValueError('label_sources must be a nonempty explicit allowlist')
    request = {**payload, 'selected_transaction_ids': sorted(set(ids)), 'as_of_time': cutoff.isoformat()}
    return request, times
