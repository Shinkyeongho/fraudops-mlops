"""Five failures injected into the changed DAG copy. Each step is a real `airflow dags test` run; afterwards the
history table and the files are read directly. Usage: inject.py   (needs an empty retraining_history table)"""
import hashlib
import json
import os
import signal
import subprocess
import time
from pathlib import Path
import pymysql
from request import HERE, command, environment

NAME = 'inject'
SOCKET = '/tmp/deep-mysql.sock'
REPORT = HERE / 'run' / 'inject-report.json'
report = {}


def root():
    return pymysql.connect(unix_socket=SOCKET, user='root', database='fraudops', autocommit=True)


def rows(request_id=None):
    with root() as c, c.cursor(pymysql.cursors.DictCursor) as cursor:
        cursor.execute('SELECT request_id, run_id, run_status, attempts, previous_run_id, reason, settings, started_at, finished_at, '
                       'comparison_key FROM retraining_history' + (' WHERE request_id=%s' if request_id else '') +
                       ' ORDER BY retraining_id', (request_id,) if request_id else ())
        return [{k: str(v) if v is not None and k.endswith('_at') else v for k, v in r.items()} for r in cursor.fetchall()]


def folder(request_id):
    return HERE / 'run' / NAME / 'service-requests' / hashlib.sha256(request_id.encode()).hexdigest()[:24]


def status(request_id):
    path = folder(request_id) / 'status.json'
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def models():
    """Every stored training result with its modification time: a second training would change this."""
    return {str(p.relative_to(HERE / 'run' / NAME)): p.stat().st_mtime_ns
            for p in sorted((HERE / 'run' / NAME / 'candidate-comparisons').rglob('result.json'))}


def start(request_id, day, home=NAME):
    env = environment('history', NAME, [f"AIRFLOW_HOME={HERE / 'run' / f'airflow-{home}'}"])
    Path(env['AIRFLOW_HOME']).mkdir(parents=True, exist_ok=True)
    if not (Path(env['AIRFLOW_HOME']) / 'airflow.db').exists():
        subprocess.run(['airflow', 'db', 'migrate'], env=env, check=True, capture_output=True)
    logs = HERE / 'run' / NAME / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    log = (logs / f'{request_id}-{home}-{int(time.time())}.txt').open('w')
    process = subprocess.Popen(command(request_id, day), env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    process.log = log.name
    return process


def wait_for(check, process, limit=400):
    """Poll until check() is true. Fails loudly if the run ends first."""
    end = time.time() + limit
    while time.time() < end:
        if check():
            return
        if process.poll() is not None:
            raise RuntimeError(f'run ended early with {process.returncode}: {process.log}')
        time.sleep(.2)
    raise TimeoutError(process.log)


def kill(process):
    os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def training(request_id):
    return lambda: status(request_id).get('phase') == 'execute' and (folder(request_id) / 'snapshot/reference_scores.csv').exists()


def record(name, **facts):
    report[name] = facts
    REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False, default=str))
    print(name, json.dumps(facts, ensure_ascii=False, default=str)[:900], flush=True)


assert not rows(), 'retraining_history must be empty'

# 1. The worker is killed while the model is training; the same request is sent again.
p = start('f1', 155)
wait_for(training('f1'), p)
time.sleep(3)
kill(p)
after_kill, before_settings = rows('f1'), rows('f1')[0]['settings']
p = start('f1', 155); code = p.wait()
final = rows('f1')
record('1_killed_while_training', status_after_kill=after_kill[0]['run_status'], exit_after_resend=code, rows=len(final),
       run_status=final[0]['run_status'], attempts=final[0]['attempts'], same_settings=final[0]['settings'] == before_settings,
       passed=len(final) == 1 and final[0]['run_status'] == 'completed' and final[0]['settings'] == before_settings)

# 2. The worker is killed after the result file is written and before the history row is closed. A lock on the row holds
#    the DAG exactly between the two writes.
p = start('f2', 169)
wait_for(training('f2'), p)
locker = root(); locker.autocommit(False)
with locker.cursor() as cursor:
    cursor.execute('SELECT run_status FROM retraining_history WHERE request_id=%s FOR UPDATE', ('f2',))
wait_for(lambda: status('f2').get('state') == 'completed', p)
time.sleep(1)
kill(p)
locker.rollback(); locker.close()
after_kill = rows('f2')
record('2_killed_before_history', status_file=status('f2').get('state'), history_after_kill=after_kill[0]['run_status'])

# 3. The database stops while the next request is training. Its first task must also repair the row of request 2.
p = start('f3', 183)
wait_for(training('f3'), p)
repaired = rows('f2')
subprocess.run(['mariadb-admin', f'--socket={SOCKET}', 'shutdown'], check=True)
code_down = p.wait()
trained_before = models()
subprocess.run(['sh', str(Path(__file__).with_name('start_db.sh'))], check=True)
for _ in range(60):
    try:
        root().close(); break
    except pymysql.err.OperationalError:
        time.sleep(.5)
f3_after = rows('f3')
report['2_killed_before_history'].update(repaired_status=repaired[0]['run_status'], next_starts_from=f3_after[0]['previous_run_id'],
    run_id=repaired[0]['run_id'], passed=after_kill[0]['run_status'] == 'running' and repaired[0]['run_status'] == 'completed'
    and f3_after[0]['previous_run_id'] == repaired[0]['run_id'])
record('2_killed_before_history', **report['2_killed_before_history'])
p = start('f3', 183); code = p.wait()
final = rows('f3')
record('3_database_down', exit_while_down=code_down, history_after_restart=f3_after[0]['run_status'], status_file_then=status('f3').get('state'),
       exit_after_resend=code, rows=len(final), run_status=final[0]['run_status'], attempts=final[0]['attempts'],
       same_settings=final[0]['settings'] == f3_after[0]['settings'], trained_again=models() != trained_before,
       passed=code_down != 0 and len(final) == 1 and final[0]['run_status'] == 'completed' and final[0]['settings'] == f3_after[0]['settings'])

# 4. A finished request is sent again.
before, files = rows(), models()
p = start('f3', 183); code = p.wait()
record('4_finished_request_again', exit=code, history_unchanged=rows() == before, results_unchanged=models() == files,
       passed=code == 0 and rows() == before and models() == files)

# 5. The same request is sent twice at the same time, from two separate Airflow homes.
files = models()
a, b = start('f5', 197), start('f5', 197, home='inject-second')
codes = [a.wait(), b.wait()]
final = rows('f5')
record('5_same_request_twice', exits=codes, rows=len(final), run_status=final[0]['run_status'], new_results=len(set(models()) - set(files)),
       passed=len(final) == 1 and final[0]['run_status'] == 'completed' and len(set(models()) - set(files)) == 1)
print('passed', [k for k, v in report.items() if v.get('passed')], 'failed', [k for k, v in report.items() if not v.get('passed')])
