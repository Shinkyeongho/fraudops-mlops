"""Drive both DAGs through their Airflow task functions and record everything that leaves the process.

The scenarios touch only what other systems see: DAG ids, task ids, DAG conf, environment variables,
SQL, result files and alert mails. They import no helper module of the pipeline, so the same file
runs unchanged against the code before and after a refactoring.

External systems are replaced at their library boundary: pymysql.connect, FraudPredictor.load,
make_candidate and the mailer module. The data is synthetic and says nothing about model quality.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
import re
import shutil
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

FEATURES = {'TransactionDT': 'float64', 'TransactionAmt': 'float64', 'card1': 'float64', 'card2': 'float64',
            'addr1': 'float64', 'D1': 'float64', 'C1': 'float64'}
SETTINGS = {'FRAUDOPS_TRAIN_START': '2026-10-01T00:00:00Z', 'FRAUDOPS_TRAIN_END': '2026-10-21T00:00:00Z',
            'FRAUDOPS_CALIBRATION_END': '2026-10-26T00:00:00Z', 'FRAUDOPS_EVALUATION_END': '2026-11-01T00:00:00Z',
            'FRAUDOPS_NEW_LABELS_AFTER': '2026-10-05T12:00:00Z', 'FRAUDOPS_LABEL_SOURCES': '["review"]'}
DB_SETTINGS = {'FRAUDOPS_DB_HOST': 'db.test', 'FRAUDOPS_DB_USER': 'reader', 'FRAUDOPS_DB_PASSWORD': 'not-a-secret'}
SERVICE_COLUMNS = ['transaction_id', 'source_dataset', 'source_transaction_id', 'amount', 'model_features',
                   'created_at', 'is_fraud', 'label_source', 'labeled_at']
DRIFT_NOW = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
ALL_SCORE_POINTS = (51, 71, 81)


class StubCandidate:
    """A deterministic model with the scikit-learn interface; C1 separates the classes, card2 adds noise."""

    def __init__(self, noise):
        self.noise = noise

    def fit(self, features, labels):
        return self

    def predict_proba(self, features):
        risk = 0.16 * features.C1.to_numpy(dtype=float) + self.noise * (features.card2.to_numpy(dtype=float) % 7)
        risk = np.clip(np.round(risk, 6), 0, 1)
        return np.column_stack((1 - risk, risk))

    def get_params(self):
        return {'noise': self.noise, 'missing': float('nan')}


def stub_make_candidate(kind, pos_weight, seed=42):
    return StubCandidate({'lightgbm': 0.02, 'xgboost': 0.035}[kind])


class StubReference:
    """The serving model of the comparison: like the candidate, but wrong about two groups of cards."""

    meta = {'algorithm': 'lightgbm'}

    def self_check(self):
        return {'n_samples': 5}

    def score(self, records):
        return [self.risk(row) for row in records]

    @staticmethod
    def risk(row):
        if row['card1'] % 13 in (0, 1) and row['C1'] >= 4:
            return 0.5
        if row['card1'] % 13 == 2 and row['C1'] == 3:
            return 0.85
        return round(min(1.0, 0.16 * row['C1'] + 0.02 * (row['card2'] % 7)), 6)


def service_rows(count=720):
    """One row per transaction over 31 days: usable rows plus every exclusion reason of the service path."""
    rows = []
    start = datetime(2026, 10, 1)
    for i in range(count):
        created = start + timedelta(minutes=62 * i)
        fraud = int(i % 5 == 0)
        c1 = (4 + i % 2 if i % 3 else 2) if fraud else (i % 4 if i % 11 else 5)
        features = {'TransactionDT': 86400 * 100 + 3720 * i, 'TransactionAmt': 10 + i % 97, 'card1': 1000 + i % 13,
                    'card2': 100 + i % 17, 'addr1': 200 + i % 5, 'D1': i % 40, 'C1': c1}
        rows.append([i + 1, 'train', i + 1, str(10 + i % 97), json.dumps(features), created, fraud, 'review',
                     created + timedelta(days=1)])
    unusable = {3: ('is_fraud', None), 7: ('label_source', 'untrusted'), 11: ('model_features', None),
                13: ('labeled_at', datetime(2026, 12, 30)), 17: ('source_transaction_id', 2),
                19: ('labeled_at', datetime(2026, 9, 1)), 23: ('amount', '-1')}
    for row, (column, value) in unusable.items():
        rows[row][SERVICE_COLUMNS.index(column)] = value
    return rows


def drift_rows(per_window, shift):
    """Scored transactions in the week before and the week of DRIFT_NOW's midnight."""
    rows = []
    for i in range(2 * per_window):
        current = i >= per_window
        week = datetime(2026, 12, 14) if current else datetime(2026, 12, 7)
        created = week + timedelta(minutes=3 * (i % per_window))
        position = (i * 7919 % per_window + 0.5) / per_window
        score = round(position ** 3 + (shift * position if current else 0), 9)
        fraud = int(i % 4 == 0)
        rows.append([i + 1, f'{20 + 400 * position * (1 + (shift if current else 0)):.2f}', created, i + 1,
                     f'{min(score, 1.0):.9f}', '2' if i % 50 == 0 else '1', fraud, 'review',
                     created + timedelta(hours=5)])
    return rows


class FakeDatabase:
    """Answers the three queries of the DAGs and keeps what they asked for."""

    def __init__(self, service=(), drift=(), policies=((1, *ALL_SCORE_POINTS),)):
        self.service, self.drift, self.policies = list(service), list(drift), list(policies)
        self.connections, self.statements = [], []

    def connect(self, **options):
        self.connections.append({key: value for key, value in options.items() if key != 'password'})
        return FakeConnection(self)

    def answer(self, sql, parameters):
        self.statements.append({'sql': ' '.join(sql.split()),
                                'parameters': [str(value) for value in parameters or ()]})
        if 'score_policies' in sql:
            # A list of policies stands for an administrator changing the policy between reads.
            return [self.policies.pop(0) if len(self.policies) > 1 else self.policies[0]], []
        if 'JOIN predictions' in sql:
            return self.drift, []
        if 'FROM transactions' in sql:
            return self.service, SERVICE_COLUMNS
        return [], []


class FakeConnection:
    def __init__(self, database):
        self.database, self.rows, self.description = database, [], []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def cursor(self):
        return self

    def execute(self, sql, parameters=None):
        self.rows, columns = self.database.answer(sql, parameters)
        self.description = [(column,) for column in columns]

    def fetchall(self):
        return list(self.rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None


def json_copy(value):
    """XCom stores JSON, so a value reaches the next task the same way here."""
    return json.loads(json.dumps(value))


def describe_error(error):
    chain = []
    while error is not None:
        chain.append(f'{type(error).__name__}: {error}')
        error = error.__cause__
    return chain


class DagRunner:
    """Call the task functions in DAG order with a fake Airflow context."""

    def __init__(self, dag_module, dag):
        self.module, self.dag = dag_module, dag

    @contextmanager
    def context(self, conf, run_id, results=()):
        dag_run = SimpleNamespace(run_id=run_id, conf=conf)
        ti = SimpleNamespace(xcom_pull=lambda task_ids: list(results))
        with patch.object(self.module, 'get_current_context', return_value={'dag_run': dag_run, 'ti': ti}):
            yield

    def call(self, task_id, *args):
        return json_copy(self.dag.get_task(task_id).python_callable(*args))

    def failure_context(self, conf, run_id, task_id, error):
        return {'dag_run': SimpleNamespace(run_id=run_id, conf=conf), 'exception': error, 'dag': self.dag,
                'ti': SimpleNamespace(dag_id=self.dag.dag_id, task_id=task_id, log_url='http://airflow.test/log')}

    def retraining(self, conf, run_id):
        record, task_id = {}, None
        try:
            with self.context(conf, run_id):
                task_id = 'fetch_transactions'
                record[task_id] = self.call(task_id)
                task_id = 'check_data'
                record[task_id] = check = self.call(task_id)
                task_id = 'choose_training_path'
                record[task_id] = chosen = self.call(task_id, check)
                task_id = chosen
                record[task_id] = result = self.call(task_id, check)
            with self.context(conf, run_id, [result, None]):
                task_id = 'finalize_result'
                record[task_id] = self.call(task_id)
            if record[chosen] == record[task_id]:
                record[chosen] = 'same as finalize_result'
        except Exception as error:
            record['failed_task'], record['error'] = task_id, describe_error(error)
            for callback in listed(self.dag.default_args['on_failure_callback']):
                callback(self.failure_context(conf, run_id, task_id, error))
        return record

    def drift(self, conf, run_id):
        with self.context(conf, run_id):
            try:
                report = self.call('measure_distribution')
                return {'finalize_result': self.call('finalize_result', report)}
            except Exception as error:
                return {'error': describe_error(error)}


def listed(value):
    return value if isinstance(value, (list, tuple)) else [value]


def describe_dag(dag):
    return {'dag_id': dag.dag_id, 'schedule': str(dag.schedule), 'catchup': dag.catchup,
            'max_active_runs': dag.max_active_runs, 'tags': sorted(dag.tags), 'timeout': str(dag.dagrun_timeout),
            'tasks': {task.task_id: {'upstream': sorted(task.upstream_task_ids), 'retries': task.retries,
                                     'retry_delay': str(task.retry_delay), 'timeout': str(task.execution_timeout),
                                     'trigger_rule': str(task.trigger_rule.value)} for task in dag.tasks}}


def saved_files(root):
    """Every file below the output folder; the content of JSON files, the shape of tables."""
    files = {}
    comparisons = {path.parent.name: comparison_name(path) for path in root.glob('candidate-comparisons/*/result.json')}
    for path in sorted(root.rglob('*')):
        name = '/'.join(comparisons.get(part, part) for part in path.relative_to(root).parts)
        if path.is_dir() or path.suffix == '.lock':
            continue
        if path.name == 'source-rows.json':
            files[name] = {'rows': len(json.loads(path.read_text(encoding='utf-8'))['data'])}
        elif path.suffix == '.json':
            files[name] = json.loads(path.read_text(encoding='utf-8'))
        elif path.suffix == '.parquet':
            files[name] = table_summary(pd.read_parquet(path))
        elif path.suffix == '.csv':
            files[name] = table_summary(pd.read_csv(path))
        else:
            files[name] = 'present'
    return files


def comparison_name(result_path):
    """A comparison folder is named after a hash that covers the pipeline's source code; name it by content."""
    result = json.loads(result_path.read_text(encoding='utf-8'))
    counts = result['counts']
    return f"{result['candidate_model']}, {counts['train_rows']} + {counts['validation_rows']} rows"


def table_summary(frame):
    return {'rows': len(frame), 'columns': list(frame.columns),
            'sums': {column: round(float(frame[column].astype(float).sum()), 6)
                     for column in frame.columns if pd.api.types.is_numeric_dtype(frame[column])}}


def hide_folders_and_hashes(value, root):
    if isinstance(value, dict):
        return {hide_folders_and_hashes(key, root): hide_folders_and_hashes(item, root) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [hide_folders_and_hashes(item, root) for item in value]
    if isinstance(value, str):
        value = value.replace(str(root), '<root>').replace('\\', '/')
        return re.sub(r'\b[0-9a-f]{64}\b', '<sha256>', value)
    return value


def hide_clock(value):
    if isinstance(value, dict):
        return {key: '<clock>' if key in ('failed_at', 'measured_at') else hide_clock(item)
                for key, item in value.items()}
    if isinstance(value, list):
        return [hide_clock(item) for item in value]
    if isinstance(value, str):
        return re.sub(r'(실패 시각\(UTC\): )\S+', r'\1<clock>', value)
    return value


@contextmanager
def environment(root, **extra):
    """Only the variables below are visible to the DAGs."""
    schema = root / 'input_schema.json'
    schema.write_text(json.dumps(FEATURES), encoding='utf-8')
    fixed = {'FRAUDOPS_RETRAIN_OUTPUT': str(root / 'runs'), 'FRAUDOPS_INPUT_SCHEMA': str(schema),
             'FRAUDOPS_ML_SOURCE': os.environ['FRAUDOPS_ML_SOURCE'], 'FRAUDOPS_MODEL_ARTIFACTS': str(root / 'models'),
             'FRAUDOPS_REFERENCE_VERSION': '1', 'FRAUDOPS_REFERENCE_MODEL_URI': 'models/1',
             'FRAUDOPS_MIN_EVALUATION_FRAUD': '20', 'FRAUDOPS_ALERT_EMAIL_TO': 'ops@example.test',
             'FRAUDOPS_MAILER_MODULE': 'golden_mailer', **SETTINGS, **extra}
    kept = {key: value for key, value in os.environ.items() if not key.startswith('FRAUDOPS_')}
    with patch.dict(os.environ, {**kept, **fixed}, clear=True):
        yield


@contextmanager
def outside_world(database, mails):
    import config
    import pymysql
    from serving.predictor import FraudPredictor
    import training.candidates

    # Set once and kept: patch.dict(sys.modules) would also drop modules that pandas imports meanwhile.
    mailer = sys.modules.setdefault('golden_mailer', ModuleType('golden_mailer'))
    mailer.send_mail = lambda *, to, subject, body: mails.append({'to': to, 'subject': subject, 'body': body})
    with patch.object(pymysql, 'connect', database.connect), \
            patch.object(FraudPredictor, 'load', lambda *args, **kwargs: StubReference()), \
            patch.object(training.candidates, 'make_candidate', stub_make_candidate), \
            patch.object(config, 'RETRAIN_MIN_NEW_LABELS', 200), patch.object(config, 'RETRAIN_MIN_NEW_FRAUD', 40):
        yield


def service_conf(request_id, selected=(1, 2, 4, 8, 12, 600, 9999), **extra):
    return {'service_request': {'request_id': request_id, 'selected_transaction_ids': list(selected),
                                'reason': 'golden', 'as_of_time': '2026-12-08T00:00:00Z'}, **extra}


def service_scenarios(runner, root):
    database, mails, records = FakeDatabase(service_rows()), [], {}
    with environment(root, **DB_SETTINGS), outside_world(database, mails):
        records['compared'] = runner.retraining(service_conf('service-1'), 'run-1')
        records['same request again'] = runner.retraining(service_conf('service-1'), 'run-2')
        records['new request, same inputs'] = runner.retraining(service_conf('service-2'), 'run-3')
        records['same id, other inputs'] = runner.retraining(service_conf('service-1', selected=(1,)), 'run-4')
        records['two candidates'] = runner.retraining(service_conf('service-3', candidate_model='both'), 'run-5')
        records['nothing selected is usable'] = runner.retraining(service_conf('service-4', selected=(4,)), 'run-6')
        records['too many settings'] = runner.retraining(service_conf('service-5', register_challenger=True), 'run-7')
        # Other rows than above: a finished comparison of the same inputs would be reused before this check.
        database.service = service_rows(700)
        with patch.dict(os.environ, {'FRAUDOPS_MIN_EVALUATION_FRAUD': '5000'}):
            records['too little evaluation fraud'] = runner.retraining(service_conf('service-6', (1, 2)), 'run-8')
        database.service = service_rows(60)
        records['too few labels'] = runner.retraining(service_conf('service-7'), 'run-9')
        database.service = service_rows()  # more labels arrived, but the request ID already has its answer
        records['skipped request again'] = runner.retraining(service_conf('service-7'), 'run-14')
        import pymysql

        def refuse(**_):
            raise pymysql.err.OperationalError(2003, 'refused')

        with patch.object(pymysql, 'connect', refuse):
            records['database down'] = runner.retraining(service_conf('service-8'), 'run-10')
        with patch.object(StubCandidate, 'fit', side_effect=RuntimeError('fit stopped')):
            database.service = service_rows()
            records['training fails'] = runner.retraining(service_conf('service-9', candidate_model='xgboost'), 'run-11')
        records['retry after failure'] = runner.retraining(service_conf('service-9', candidate_model='xgboost'), 'run-12')
        # dagrun_timeout: Airflow skips the running task, so only the DAG callback reports the run.
        with patch.object(StubCandidate, 'fit', side_effect=KeyboardInterrupt()):
            try:
                runner.retraining(service_conf('service-10', selected=(1, 2)), 'run-13')
            except KeyboardInterrupt:
                pass
        status = max(root.glob('runs/service-requests/*/status.json'), key=lambda path: path.stat().st_mtime_ns)
        stopped = {**json.loads(status.read_text(encoding='utf-8')), 'state': 'running'}
        status.write_text(json.dumps(stopped), encoding='utf-8')
        for callback in listed(runner.dag.on_failure_callback):
            callback({**runner.failure_context(service_conf('service-10'), 'run-13', 'train_candidate', None),
                      'reason': 'timed_out'})
    return {'runs': records, 'mails': mails, 'connections': database.connections, 'statements': database.statements,
            'files': saved_files(root / 'runs')}


def prepared_snapshot(root):
    """The Gold snapshot of the first service request, reused as the administrator's prepared snapshot."""
    source = next(path for path in sorted((root / 'runs' / 'service-requests').glob('*/snapshot')))
    target = root / 'prepared'
    shutil.copytree(source, target)
    return target, json.loads((target / 'snapshot_audit.json').read_text(encoding='utf-8'))['as_of_day']


def snapshot_scenarios(runner, root, prepared, as_of_day):
    mails, records = [], {}
    points = {'signal': 40, 'auth': 60, 'block': 75}

    def admin(request_id, ids, **extra):
        return {'as_of_day': as_of_day, 'admin_request': {
            'request_id': request_id, 'transaction_ids': ids, 'id_namespace': 'snapshot_transaction_id'}, **extra}

    location = {'FRAUDOPS_RETRAIN_SNAPSHOT': str(prepared)}
    with environment(root, **location), outside_world(FakeDatabase(), mails):
        records['snapshot'] = runner.retraining({'as_of_day': as_of_day}, 'run-1')
        records['snapshot again'] = runner.retraining({'as_of_day': as_of_day}, 'run-1')
        records['snapshot, two candidates'] = runner.retraining(
            {'as_of_day': as_of_day, 'candidate_model': 'both'}, 'run-2')
        records['snapshot, own points'] = runner.retraining(
            {'as_of_day': as_of_day, 'score_policy': points}, 'run-3')
        records['admin'] = runner.retraining(admin('admin-1', ['1', 2, 4, 600, 'x']), 'run-4')
        records['admin again'] = runner.retraining(admin('admin-1', ['1', 2, 4, 600, 'x']), 'run-5')
        records['admin, other inputs'] = runner.retraining(admin('admin-1', ['1']), 'run-6')
        records['admin, nothing usable'] = runner.retraining(admin('admin-2', ['x', 600]), 'run-7')
        records['admin, nothing usable again'] = runner.retraining(admin('admin-2', ['x', 600]), 'run-11')
        records['admin, bad namespace'] = runner.retraining(
            {'as_of_day': as_of_day, 'admin_request': {'request_id': 'a', 'transaction_ids': [1],
                                                       'id_namespace': 'db'}}, 'run-8')
        for name, conf in {'both requests': {**service_conf('s'), **admin('a', [1])},
                           'register is text': {'as_of_day': 1, 'register_challenger': 'yes'},
                           'two candidates cannot register': {'as_of_day': 1, 'candidate_model': 'both',
                                                              'register_challenger': True},
                           'admin with two candidates': admin('a', [1], candidate_model='both'),
                           'no day': {}, 'negative day': {'as_of_day': -1},
                           'service with own points': service_conf('s', score_policy=points),
                           'points out of order': {'as_of_day': 1,
                                                   'score_policy': {'signal': 9, 'auth': 8, 'block': 7}},
                           'unknown candidate': {'as_of_day': as_of_day, 'candidate_model': 'catboost'}}.items():
            records[name] = runner.retraining(conf, f'invalid {name}')
        records['other label cutoff'] = runner.retraining({'as_of_day': as_of_day + 1}, 'run-9')
    # The policy read at the start and the one read before registration differ, so registration is blocked.
    changed = FakeDatabase(policies=[(1, *ALL_SCORE_POINTS), (2, 51, 66, 81)])
    with environment(root, **location, **DB_SETTINGS), outside_world(changed, mails):
        records['policy changed before registration'] = runner.retraining(
            {'as_of_day': as_of_day, 'register_challenger': True}, 'run-10')
    return {'runs': records, 'mails': mails, 'connections': changed.connections, 'statements': changed.statements,
            'files': saved_files(root / 'runs')}


def drift_scenarios(runner, root):
    records, databases = {}, {}

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return DRIFT_NOW

    cases = {
        'stable week': (drift_rows(1200, 0.0), {}, {}),
        'drifted week with labels': (drift_rows(1200, 0.35), {}, {'FRAUDOPS_LABEL_SOURCES': '["review"]'}),
        'too few rows': (drift_rows(90, 0.35), {}, {}),
        'integration test': (drift_rows(90, 0.35), {'run_purpose': 'integration_test', 'model_version': '1'},
                             {'FRAUDOPS_LABEL_SOURCES': '["review"]'}),
        'fixed baseline and own limits': (drift_rows(1200, 0.05), {}, {
            'FRAUDOPS_DRIFT_BASELINE_START': '2026-12-01T00:00:00Z',
            'FRAUDOPS_DRIFT_BASELINE_END': '2026-12-14T00:00:00Z',
            'FRAUDOPS_DRIFT_PSI_THRESHOLD': '0.01', 'FRAUDOPS_DRIFT_PSI_ACTION': '0.02',
            'FRAUDOPS_DRIFT_MIN_RECALL_FRAUD': '5'}),
        'unknown setting': ([], {'window': 7}, {}),
        'six days': ([], {'current_start': '2026-12-14T00:00:00Z', 'current_end': '2026-12-20T00:00:00Z'},
                     {}),
        'schedule without baseline': ([], {}, {'FRAUDOPS_DRIFT_SCHEDULE': '@weekly'}),
        'minimum below the floor': ([], {}, {'FRAUDOPS_DRIFT_MIN_ROWS': '10'}),
        'no rows': ([], {}, {}),
    }
    with patch.object(runner.module, 'datetime', FixedClock):
        for name, (rows, conf, variables) in cases.items():
            database = databases[name] = FakeDatabase(drift=rows)
            with environment(root, **DB_SETTINGS, **variables), outside_world(database, []):
                if 'FRAUDOPS_LABEL_SOURCES' not in variables:
                    del os.environ['FRAUDOPS_LABEL_SOURCES']
                records[name] = runner.drift(conf, f'drift {name}')
    return {'runs': records, 'connections': databases['stable week'].connections,
            'statements': {name: database.statements for name, database in databases.items()}}


def record_behavior(root):
    """Run every scenario below root and return one JSON document."""
    import fraudops_drift_monitor
    import fraudops_retraining

    retraining = DagRunner(fraudops_retraining, fraudops_retraining.retraining_dag)
    drift = DagRunner(fraudops_drift_monitor, fraudops_drift_monitor.drift_dag)
    folders = {name: root / name for name in ('service', 'snapshot', 'drift')}
    for folder in folders.values():
        folder.mkdir(parents=True)
    service = service_scenarios(retraining, folders['service'])
    prepared, as_of_day = prepared_snapshot(folders['service'])
    behavior = {'dags': {'retraining': describe_dag(retraining.dag), 'drift': describe_dag(drift.dag)},
                'service': service,
                'snapshot': snapshot_scenarios(retraining, folders['snapshot'], prepared, as_of_day),
                'drift': drift_scenarios(drift, folders['drift'])}
    # What legitimately differs between two runs: folders, content hashes and clock readings.
    return hide_clock(hide_folders_and_hashes(json_copy(behavior), root))
