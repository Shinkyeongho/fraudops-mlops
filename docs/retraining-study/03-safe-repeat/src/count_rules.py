"""How many labels each way of counting calls "new" on the eight weekly requests, using the DAG's own assess_rows().

fixed      the original DAG: windows and start of new labels never move
start_only the windows and the start of new labels move after a completed run, but the definition of "new" does not change
changed    the changed copy: labels that enter the training split for the first time also count
Nothing is trained here; a request that reaches the thresholds is treated as completed.
"""
import json
import os
import sys
from request import HERE, SELECTED, environment, iso

os.environ.update(environment('history', 'count-rules'))
sys.path.insert(0, str(HERE / 'repo/airflow/dags'))
from fraudops_retraining_history import rolling_windows
from fraudops_retraining_service import assess_rows, query_service_rows, settings_from_env
from fraudops_retraining_team import use_ml_source

use_ml_source(os.environ['FRAUDOPS_ML_SOURCE'])
from config import RETRAIN_MIN_NEW_FRAUD, RETRAIN_MIN_NEW_LABELS
base = settings_from_env()
result = {}
for rule in ('fixed', 'start_only', 'changed'):
    last, result[rule] = None, []
    for day in range(155, 205, 7):
        settings = dict(base)
        if rule != 'fixed':
            settings.update(rolling_windows(iso(day), base, 28))
            if last:
                settings.update(new_after=last['as_of'])
                if rule == 'changed':
                    settings.update(previous_train_end=last['train_end'])
        if day == 155 or rule != 'fixed':
            rows = query_service_rows(settings, [SELECTED])
        request = {'request_id': f'{rule}-{day}', 'selected_transaction_ids': [SELECTED], 'reason': 'count', 'as_of_time': iso(day)}
        counts = assess_rows(rows, request, settings)[1]
        trains = counts['new_confirmed'] >= RETRAIN_MIN_NEW_LABELS and counts['train_fraud'] >= RETRAIN_MIN_NEW_FRAUD
        result[rule].append({'day': day, **counts, 'trains': trains})
        print(rule, result[rule][-1], flush=True)
        if trains:
            last = {'as_of': iso(day), 'train_end': settings['train_end']}
(HERE / 'run/count-rules.json').write_text(json.dumps(result, indent=1))
