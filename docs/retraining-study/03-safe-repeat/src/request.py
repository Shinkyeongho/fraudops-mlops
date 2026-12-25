"""Run one retraining request through the real DAG: request.py <original|history> <output name> <request id> <as-of day> [KEY=VALUE ...]"""
import json
import os
import subprocess
import sys
from pathlib import Path
import pandas as pd
from paths import HERE

ORIGIN = pd.Timestamp('2026-01-01', tz='UTC')
iso = lambda day: (ORIGIN + pd.to_timedelta(day, unit="D")).isoformat()
FIRST = 155      # first request; its splits are the fixed environment values of the original DAG


def environment(code, name, extra=()):
    dags = HERE / ('repo' if code == 'history' else 'original') / 'airflow/dags'
    evaluation_end = FIRST - 28
    env = {**os.environ, 'AIRFLOW_HOME': str(HERE / 'run' / f'airflow-{name}'), 'AIRFLOW__CORE__DAGS_FOLDER': str(dags),
           'AIRFLOW__CORE__LOAD_EXAMPLES': 'False', 'PYTHONWARNINGS': 'ignore', 'PYTHONDONTWRITEBYTECODE': '1',
           'PATH': str(Path(sys.executable).parent) + ':' + os.environ['PATH'], 'OMP_NUM_THREADS': '2',
           'FRAUDOPS_DB_HOST': '127.0.0.1', 'FRAUDOPS_DB_PORT': '33306', 'FRAUDOPS_DB_USER': 'reader',
           'FRAUDOPS_DB_PASSWORD': 'local-only', 'FRAUDOPS_HISTORY_DB_USER': 'history',
           'FRAUDOPS_HISTORY_DB_PASSWORD': 'local-only', 'FRAUDOPS_RETRAIN_OUTPUT': str(HERE / 'run' / name),
           'FRAUDOPS_ML_SOURCE': str(HERE / 'repo/ml'), 'FRAUDOPS_INPUT_SCHEMA': str(HERE / 'run/input_schema.json'),
           'FRAUDOPS_REFERENCE_VERSION': '1', 'FRAUDOPS_REFERENCE_MODEL_URI': str(HERE / 'run/reference-model'),
           'FRAUDOPS_MODEL_ARTIFACTS': str(HERE / 'run/reference'), 'FRAUDOPS_LABEL_SOURCES': '["ieee-cis-replay"]',
           'FRAUDOPS_TRAIN_START': iso(60), 'FRAUDOPS_TRAIN_END': iso(evaluation_end - 37),
           'FRAUDOPS_CALIBRATION_END': iso(evaluation_end - 21), 'FRAUDOPS_EVALUATION_END': iso(evaluation_end),
           'FRAUDOPS_NEW_LABELS_AFTER': iso(60), 'FRAUDOPS_LABEL_DELAY_DAYS': '28',
           'FRAUDOPS_RETRAIN_HISTORY': 'on' if code == 'history' else 'off'}
    env.update(pair.split('=', 1) for pair in extra)
    return env


def command(request_id, as_of_day):
    conf = {'candidate_model': 'lightgbm', 'service_request': {
        'request_id': request_id, 'selected_transaction_ids': [SELECTED], 'reason': 'repeated-run test',
        'as_of_time': iso(as_of_day)}}
    return ['airflow', 'dags', 'test', 'fraudops_retraining', '--conf', json.dumps(conf)]


SELECTED = json.loads((HERE / 'run/selected.json').read_text()) if (HERE / 'run/selected.json').exists() else None

if __name__ == '__main__':
    code, name, request_id, day, *extra = sys.argv[1:]
    env = environment(code, name, extra)
    Path(env['AIRFLOW_HOME']).mkdir(parents=True, exist_ok=True)
    if not (Path(env['AIRFLOW_HOME']) / 'airflow.db').exists():
        subprocess.run(['airflow', 'db', 'migrate'], env=env, check=True, capture_output=True)
    logs = HERE / 'run' / name / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / f'{request_id}.txt').open('a') as log:
        done = subprocess.run(command(request_id, int(day)), env=env, stdout=log, stderr=subprocess.STDOUT)
    print(name, request_id, day, 'exit', done.returncode)
