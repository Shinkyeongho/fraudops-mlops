"""Drive the backend API through HTTP and record everything that leaves the process.

The scenarios use only what other systems see: routes, headers, environment variables, table names, mails
and requests to Airflow. The few classes they need are looked up by name in whichever backend module holds
them, so the same file runs unchanged against the code before and after a refactoring.

External systems are replaced at their library boundary: smtplib, urllib, the database clock. The payments
are synthetic.
"""

import base64
from contextlib import redirect_stderr
from datetime import datetime, timedelta
from decimal import Decimal
import hashlib
from importlib import import_module
import io
import json
import logging
import os
import pkgutil
import re
import smtplib
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import urllib.request

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, insert, select, update
from sqlalchemy.pool import StaticPool

TOKEN = 'demo-token-' + 'd' * 32
PG, ADMIN = {'X-API-Key': 'pg-key'}, {'X-API-Key': 'admin-key'}
ACCOUNT = {**PG, 'Authorization': f'Bearer {TOKEN}'}
ENVIRONMENT = {
    'FRAUDOPS_PG_KEY': 'pg-key', 'FRAUDOPS_ADMIN_KEY': 'admin-key', 'FRAUDOPS_PASS_DEMO_KEY': 'pass-key',
    'FRAUDOPS_AUTH_METHOD': 'PASS_MOCK', 'FRAUDOPS_PASSKEY_ORIGIN': 'http://localhost:5173',
    'FRAUDOPS_PASSKEY_DEMO_TOKEN': TOKEN, 'FRAUDOPS_EMAIL_DEMO_TOKEN': TOKEN,
    'FRAUDOPS_EMAIL_DEMO_ADDRESS': 'checkout@example.test', 'FRAUDOPS_SMTP_HOST': 'smtp.example.test',
    'FRAUDOPS_SMTP_USER': 'user', 'FRAUDOPS_SMTP_PASSWORD': 'not-a-secret', 'FRAUDOPS_SMTP_FROM': 'sender@example.test',
    'FRAUDOPS_AIRFLOW_URL': 'http://airflow.test/', 'FRAUDOPS_AIRFLOW_USERNAME': 'api',
    'FRAUDOPS_AIRFLOW_PASSWORD': 'not-a-secret',
}
# Values that differ on every run: identifiers, WebAuthn challenges and session cookies, and wall-clock times
# (the clock of the scenarios has whole seconds).
RANDOM = re.compile(r'\b[0-9a-f]{32}\b|(?<=fraudops_admin_session=)[\w-]{43}|(?<="challenge": ")[\w-]{43}')
CLOCK = re.compile(r'(?<="as_of_time": ")[^"]+|\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d\.\d+(?:Z|\+00:00)?|(?<=expires=)[^;]+')


def component(name):
    package = import_module('backend')
    for module in pkgutil.walk_packages(package.__path__, 'backend.'):
        if module.name.rpartition('.')[2] in {'frontend_demo', 'docs'}:
            continue
        found = getattr(import_module(module.name), name, None)
        if found is not None:
            return found
    raise LookupError(name)


class Recorder:
    """One application with its own database; every call and its effects are appended to one log."""

    def __init__(self, settings=(), *, sessions=False, scorer=None):
        self.now = [datetime(2026, 12, 11, 1)]
        self.log, self.sql, self.known = [], [], {}
        self.airflow = {}
        self.settings = {**ENVIRONMENT, **dict(settings)}
        self.sessions, self.scorer = sessions, scorer

    def __enter__(self):
        try:
            return self.start()
        except Exception:
            self.stop()
            raise

    def __exit__(self, *_):
        self.http.close()
        self.stop()

    def stop(self):
        for item in reversed(self.patches):
            item.stop()

    def start(self):
        self.patches = [patch.dict(os.environ, self.settings), patch.object(smtplib, 'SMTP_SSL', self.smtp),
                        patch.object(urllib.request.OpenerDirector, 'open', self.open_airflow)]
        for item in self.patches:
            item.start()
        self.mail_error = None
        self.engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
        self.tables = component('schema')
        self.tables.create_all(self.engine)
        event.listen(self.engine, 'before_cursor_execute',
                     lambda _c, _u, statement, *_: self.sql.append(' '.join(statement.split())))
        self.store = component('Store')(self.engine, clock=lambda: self.now[0])
        options = {}
        if self.sessions:
            options['admin_sessions'] = component('AdminSessions')(
                'operator', 'fixture-password', origins={'http://testserver'}, secure_cookie=False)
        self.app = component('create_app')(store=self.store, scorer=self.scorer or component('DemoScorer')(), **options)
        self.http = TestClient(self.app)
        return self

    # ---------- external systems ----------
    def smtp(self, host, port, timeout, context):
        def send(message):
            if self.mail_error is not None:
                raise self.mail_error
            headers = [message['From'], message['To'], message['Subject']]
            self.log.append({'mail': {'server': [host, port, timeout], 'headers': headers, 'body': message.get_content()}})
            code = re.search(r'\d{6}', message.get_content())
            self.code = code and code[0]
        return SimpleNamespace(login=lambda *account: self.log.append({'smtp_login': list(account)}),
                               send_message=send, close=lambda: None)

    def open_airflow(self, request, data=None, timeout=None):
        body = json.loads(request.data) if request.data else None
        headers = dict(request.header_items())
        self.log.append({'airflow': [request.get_method(), request.full_url, body, headers, timeout]})
        answer = self.airflow.get((request.get_method(), request.full_url.removeprefix('http://airflow.test')), 404)
        if callable(answer):
            answer = answer(body)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            raise HTTPError(request.full_url, answer, 'test', {}, io.BytesIO())
        return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())

    # ---------- calls ----------
    def call(self, method, path, headers=None, **request):
        response = self.http.request(method, path, headers=headers, **request)
        kept = {name: value for name, value in response.headers.items()
                if name in {'cache-control', 'set-cookie', 'retry-after', 'allow', 'content-type'}}
        try:
            body = response.json()
        except ValueError:
            body = response.text
        self.log.append({'call': [method, path], 'status': response.status_code, 'headers': kept, 'body': body})
        return body

    def pay(self, key, amount, currency='USD', headers=PG, **fields):
        return self.call('POST', '/transactions', {**headers, 'Idempotency-Key': key},
                         json={'amount': amount, 'currency': currency, **fields})

    def later(self, **time):
        self.now[0] += timedelta(**time)

    def result(self):
        def text(value):
            return value.hex() if isinstance(value, bytes) else str(value)

        with self.engine.connect() as db:
            rows = {table.name: [{name: text(value) for name, value in row.items()}
                                 for row in db.execute(select(table)).mappings()]
                    for table in self.tables.sorted_tables}
        return {'log': self.stable(self.log), 'tables': self.stable(without_secrets(rows)), 'sql': self.sql}

    def stable(self, value):
        """Number random identifiers in order of appearance, so that two recordings can be compared."""
        text = CLOCK.sub('<now>', json.dumps(value, ensure_ascii=False, default=str))
        return json.loads(RANDOM.sub(lambda match: f'<id{self.known.setdefault(match[0], len(self.known) + 1)}>', text))


def without_secrets(rows):
    """Keep whether a random or keyed value is stored; its bytes differ on every run."""
    for table in rows.values():
        for row in table:
            for name in ('code_digest', 'challenge', 'public_key', 'credential_hash', 'created_at'):
                if row.get(name) not in (None, 'None') and (name != 'created_at' or 'changed_by' in row):
                    row[name] = '<set>'
    return rows


# ---------- scenarios ----------
def payments():
    with Recorder() as api:
        api.call('GET', '/health')
        api.call('GET', '/health/ready')
        api.call('GET', '/unknown')
        api.pay('no-key', 10, headers={})
        api.pay('wrong-key', 10, headers={'X-API-Key': 'other'})
        api.call('POST', '/transactions', PG, json={'amount': 10, 'currency': 'USD'})
        for invalid in ({'amount': -1}, {'currency': 'usd'}, {'features': {'IsFraud': 1}}, {'amount': 1.0000001},
                        {'features': {'C1': True}}, {'features': {'C1': [1]}}):
            api.pay('invalid', **{'amount': 10, **invalid})
        for number, amount in enumerate((0, 10, 50.99, 51, 70.99, 71, 80.99, 81, 100, 250)):
            api.pay(f'amount-{number}', amount, features={'card1': 1, 'note': None})
        api.pay('amount-1', 10, features={'card1': 1, 'note': None})
        api.pay('amount-1', 11)
        api.pay('amount-1', 10, currency='KRW')
        api.call('GET', '/transactions/1', PG)
        api.call('GET', '/transactions/999', PG)
        api.call('GET', '/transactions/word', PG)
        for path in ('/transactions/6/email/send', '/transactions/6/passkey/options', '/passkeys/register/options'):
            api.call('POST', path, ACCOUNT)
        return api.result()


def mock_pass():
    demo = {'X-API-Key': 'pass-key'}
    with Recorder() as api:
        for number, outcome in enumerate(('verified', 'failed', 'unavailable')):
            payment = api.pay(f'pass-{number}', 75)
            url = f"/demo/pass/{payment['transaction_id']}/{payment['authentication']['challenge_id']}"
            api.call('POST', url, PG, json={'result': outcome})
            api.call('POST', url, demo, json={'result': 'other'})
            api.call('POST', url.rpartition('/')[0] + '/unknown!', demo, json={'result': outcome})
            api.call('POST', url, demo, json={'result': outcome})
            api.call('POST', url, demo, json={'result': 'verified'})
            api.call('POST', f"/transactions/{payment['transaction_id']}/pass/retry", PG)
        late = api.pay('pass-late', 72)
        route = f"/transactions/{late['transaction_id']}"
        api.call('POST', route + '/pass/retry', PG)
        api.later(minutes=3)
        api.call('POST', f"/demo/pass/{late['transaction_id']}/{late['authentication']['challenge_id']}", demo,
                 json={'result': 'verified'})
        api.later(minutes=1)
        second = api.call('POST', route + '/pass/retry', PG)
        api.call('POST', route + '/pass/retry', PG)
        api.later(minutes=1, seconds=59)
        api.call('GET', route, PG)
        api.later(seconds=1)
        api.call('POST', f"/demo/pass/{late['transaction_id']}/{second['authentication']['challenge_id']}", demo,
                 json={'result': 'verified'})
        api.call('POST', route + '/pass/retry', PG)
        api.pay('pass-gone', 72)
        api.later(minutes=7)
        api.call('POST', '/transactions/5/pass/retry', PG)
        api.call('POST', '/transactions/999/pass/retry', PG)
        return api.result()


def administration():
    reviews = component('Score')

    class ReviewScorer:
        def score(self, amount, features, *, currency):
            if currency == 'KRW':
                return reviews(None, '3', 'MODEL_BUSY')
            return reviews(Decimal(str(amount)) / 100, '3', 'SCORED', ('NEW_CATEGORY:id_31=x',) if features else ())

    with Recorder(scorer=ReviewScorer()) as api:
        for number, amount in enumerate((10, 60, 75, 90, 95)):
            api.pay(f'tx-{number}', amount, features={'id_31': 'x'} if number % 2 else {})
            api.later(hours=5)
        api.pay('held', 20, currency='KRW')
        labels = api.tables.tables['fraud_labels']
        with api.engine.begin() as db:
            db.execute(insert(labels).values(transaction_id=2, is_fraud=1, labeled_at=datetime(2026, 12, 11, 9)))
            db.execute(insert(labels).values(transaction_id=4, is_fraud=0, labeled_at=datetime(2026, 12, 12, 9)))
        for path in ('/admin/transactions', '/admin/transactions?limit=2', '/admin/transactions?limit=2&before_id=5',
                     '/admin/transactions?review_only=true', '/admin/transactions?limit=0', '/admin/transactions/2',
                     '/admin/transactions/3', '/admin/transactions/2?include_review=true',
                     '/admin/transactions/4?include_review=true', '/admin/transactions/1?include_review=true',
                     '/admin/transactions/999', '/admin/alerts', '/admin/alerts?limit=1', '/admin/alerts?before_id=5',
                     '/admin/dashboard', '/admin/dashboard?day=2026-12-11', '/admin/dashboard?day=2026-12-12',
                     '/admin/dashboard?day=2026-12-10', '/admin/dashboard?day=bad', '/admin/dashboard?day=0001-01-01',
                     '/admin/models/current', '/admin/models/transitions', '/admin/policy'):
            api.call('GET', path, ADMIN)
            api.call('GET', path)
        for alert in (4, 4, 1, 999):
            api.call('POST', f'/admin/alerts/{alert}/read', ADMIN)
        api.call('GET', '/admin/alerts', ADMIN)
        api.call('GET', '/admin/alerts?unread_only=false', ADMIN)
        api.call('GET', '/admin/dashboard', ADMIN)
        transition = {'action': 'promote', 'expected_version': '1', 'target_version': '2', 'reason': 'ok'}
        api.call('POST', '/admin/models/transitions', {**ADMIN, 'Idempotency-Key': 'a' * 32}, json=transition)
        with patch.dict(os.environ, {'FRAUDOPS_ADMIN_KEY': ''}):
            api.call('GET', '/admin/alerts', ADMIN)
        return api.result()


def email_checkout():
    with Recorder({'FRAUDOPS_AUTH_METHOD': 'EMAIL_OTP'}) as api:
        api.call('GET', '/health/ready')
        api.pay('anonymous', 75)
        api.pay('other-account', 75, headers={**PG, 'Authorization': 'Bearer other'})
        api.pay('low', 10, headers=ACCOUNT)
        first = api.pay('first', 75, headers=ACCOUNT)
        route = f"/transactions/{first['transaction_id']}/email"

        def verify(code, challenge=None, route=route, payment=first):
            return api.call('POST', route + '/verify', ACCOUNT, json={
                'challenge_id': challenge or payment['authentication']['challenge_id'], 'code': code})

        api.call('GET', f"/transactions/{first['transaction_id']}", PG)
        api.call('POST', route + '/send', PG)
        verify('123456')
        api.mail_error = ConnectionRefusedError()
        api.call('POST', route + '/send', ACCOUNT)
        api.mail_error = None
        api.call('POST', route + '/send', ACCOUNT)
        sent = api.code
        api.call('POST', route + '/send', ACCOUNT)
        api.call('POST', route + '/retry', ACCOUNT)
        verify('12345')
        verify('123456', challenge='f' * 32)
        wrong = f'{(int(sent) + 1) % 1_000_000:06d}'
        verify(wrong)
        verify(sent)
        verify(sent)
        for path in ('pass/retry', 'passkey/options'):
            api.call('POST', f"/transactions/{first['transaction_id']}/{path}", ACCOUNT)

        blocked = api.pay('blocked', 76, headers=ACCOUNT)
        route = f"/transactions/{blocked['transaction_id']}/email"
        api.call('POST', route + '/send', ACCOUNT)
        wrong = f'{(int(api.code) + 1) % 1_000_000:06d}'
        for _ in range(6):
            verify(wrong, route=route, payment=blocked)

        late = api.pay('late', 77, headers=ACCOUNT)
        route = f"/transactions/{late['transaction_id']}/email"
        api.call('POST', route + '/send', ACCOUNT)
        api.later(minutes=3)
        verify(api.code, route=route, payment=late)
        retried = api.call('POST', route + '/retry', ACCOUNT)
        verify(api.code, route=route, payment=late)
        api.later(minutes=3)
        verify(api.code, route=route, payment=retried)
        api.call('POST', route + '/retry', ACCOUNT)
        owners = api.tables.tables['passkey_transactions']
        with api.engine.begin() as db:
            db.execute(update(owners).where(owners.c.transaction_id == 1).values(account_id='fraudops-demo'))
        for path, headers in (('/transactions/1', ACCOUNT), ('/admin/transactions/1', ADMIN)):
            api.call('GET', path, headers)  # a payment of another customer
        api.call('GET', '/admin/alerts', ADMIN)
        api.call('GET', '/admin/transactions', ADMIN)
        api.call('GET', '/admin/dashboard', ADMIN)
        api.log = [without_codes(entry) for entry in api.log]
        return api.result()


def without_codes(entry):
    if 'mail' in entry:
        entry['mail']['body'] = re.sub(r'\d{6}', '<code>', entry['mail']['body'])
    return entry


def base64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip('=')


class Authenticator:
    """A software passkey: it answers WebAuthn options as a browser would."""

    def __init__(self):
        self.key, self.credential_id, self.counter = ec.generate_private_key(ec.SECP256R1()), b'test-authenticator', 0

    def reply(self, options, kind, origin, **response):
        client = json.dumps({'type': kind, 'challenge': options['public_key']['challenge'], 'origin': origin,
                             'crossOrigin': False}).encode()
        name = base64url(self.credential_id)
        encoded = {field: base64url(value) for field, value in response.items()}
        return client, {'id': name, 'rawId': name, 'type': 'public-key',
                        'response': {'clientDataJSON': base64url(client), **encoded}}

    def register(self, options, origin='http://localhost:5173'):
        point = self.key.public_key().public_numbers()
        key = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: point.x.to_bytes(32), -3: point.y.to_bytes(32)})
        data = (hashlib.sha256(b'localhost').digest() + b'\x45' + bytes(20) + len(self.credential_id).to_bytes(2)
                + self.credential_id + key)
        attestation = cbor2.dumps({'fmt': 'none', 'attStmt': {}, 'authData': data})
        return self.reply(options, 'webauthn.create', origin, attestationObject=attestation)[1]

    def sign(self, options):
        self.counter += 1
        data = hashlib.sha256(b'localhost').digest() + b'\x05' + self.counter.to_bytes(4)
        client, reply = self.reply(options, 'webauthn.get', 'http://localhost:5173', authenticatorData=data)
        signature = self.key.sign(data + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        reply['response'].update(signature=base64url(signature), userHandle=None)
        return reply


def passkey_checkout():
    device = Authenticator()
    with Recorder({'FRAUDOPS_AUTH_METHOD': 'PASSKEY'}) as api:
        api.call('GET', '/health/ready')
        api.pay('anonymous', 75)
        first = api.pay('first', 75, headers=ACCOUNT)
        api.pay('blocked', 90, headers=ACCOUNT)
        route = f"/transactions/{first['transaction_id']}/passkey"
        api.call('POST', route + '/options', ACCOUNT)
        api.call('POST', '/passkeys/register/options')
        options = api.call('POST', '/passkeys/register/options', ACCOUNT)
        for origin in ('https://example.com', 'http://localhost:5173', 'http://localhost:5173'):
            api.call('POST', '/passkeys/register/verify', ACCOUNT, json={
                'request_id': options['request_id'], 'credential': device.register(options, origin)})
        again = api.call('POST', '/passkeys/register/options', ACCOUNT)
        api.call('POST', '/passkeys/register/verify', ACCOUNT, json={
            'request_id': again['request_id'], 'credential': device.register(again)})
        expired = api.call('POST', '/passkeys/register/options', ACCOUNT)

        def verify(options, credential, route=route):
            return api.call('POST', route + '/verify', ACCOUNT, json={
                'challenge_id': options['challenge_id'], 'credential': credential})

        options = api.call('POST', route + '/options', ACCOUNT)
        verify(options, {})
        verify({'challenge_id': 'f' * 32}, device.sign(options))
        api.call('POST', route + '/retry', ACCOUNT)
        verify(options, device.sign(options))
        verify(options, device.sign(options))
        api.call('POST', route + '/options', ACCOUNT)
        late = api.pay('late', 76, headers=ACCOUNT)
        route = f"/transactions/{late['transaction_id']}/passkey"
        options = api.call('POST', route + '/options', ACCOUNT)
        api.later(minutes=3)
        api.call('POST', '/passkeys/register/verify', ACCOUNT, json={
            'request_id': expired['request_id'], 'credential': device.register(expired)})
        verify(options, device.sign(options), route)
        api.call('POST', route + '/retry', ACCOUNT)
        second = api.call('POST', route + '/options', ACCOUNT)
        verify(second, device.sign(options), route)
        api.later(minutes=3)
        verify(second, device.sign(second), route)
        for path in ('pass/retry', 'email/send'):
            api.call('POST', f"/transactions/{late['transaction_id']}/{path}", ACCOUNT)
        api.call('GET', '/admin/transactions', ADMIN)
        return api.result()


def sign_in(api):
    api.call('POST', '/admin/login', json={'username': 'operator', 'password': 'fixture-password'})


def admin_sessions():
    with Recorder({'FRAUDOPS_MODEL_ROLLOUT_ENABLED': '1'}, sessions=True) as api:
        api.call('GET', '/admin/me')
        api.call('GET', '/admin/policy')
        api.call('POST', '/admin/login', json={'username': 'operator', 'password': 'wrong'})
        api.call('POST', '/admin/login', {'Origin': 'http://other.test'},
                 json={'username': 'operator', 'password': 'fixture-password'})
        api.call('POST', '/admin/login', {'Sec-Fetch-Site': 'cross-site'},
                 json={'username': 'operator', 'password': 'fixture-password'})
        sign_in(api)
        api.call('GET', '/admin/me')
        api.call('GET', '/admin/policy')
        change = {'expected_id': 1, 'signal': 40, 'auth': 60, 'block': 80, 'reason': ' 조정 '}
        key = {'Idempotency-Key': 'a' * 32}
        for headers, fields in ((key, {}), (key, {}), (key, {'reason': 'other'}), ({'Idempotency-Key': 'b' * 32}, {}),
                                ({'Idempotency-Key': 'c' * 32}, {'expected_id': 2}), ({'Idempotency-Key': 'short'}, {}),
                                ({'Idempotency-Key': 'd' * 32}, {'expected_id': 2, 'auth': 40}),
                                ({**key, 'Origin': 'http://other.test'}, {})):
            api.call('POST', '/admin/policy', headers, json={**change, **fields})
        api.call('GET', '/admin/policy')
        api.pay('new-policy', 60)
        api.pay('new-policy-block', 80)
        promote = {'action': 'promote', 'expected_version': '1', 'target_version': '2', 'reason': '검증 완료'}
        for headers, fields in ((key, {}), (key, {}), (key, {'reason': 'other'}),
                                ({'Idempotency-Key': 'b' * 32}, {'target_version': '1'}),
                                ({'Idempotency-Key': 'c' * 32}, {'action': 'rollback'}),
                                ({'Idempotency-Key': 'd' * 32}, {'action': 'rollback', 'target_version': None})):
            api.call('POST', '/admin/models/transitions', headers, json={**promote, **fields})
        api.http.cookies.set('unrelated', '1')
        items = api.call('GET', '/admin/models/transitions')['items']
        api.log[-1]['body']['items'] = sorted(items, key=lambda item: item['id'])
        api.call('POST', '/admin/logout', {'Origin': 'http://other.test'})
        api.call('POST', '/admin/logout')
        api.call('GET', '/admin/me')
        for _ in range(7):
            api.call('POST', '/admin/login', json={'username': 'x', 'password': 'y'})
        return api.result()


def airflow_requests():
    runs, dag = {}, {'is_paused': True}
    dag_path, drift_path = '/api/v2/dags/fraudops_retraining', '/api/v2/dags/fraudops_drift_monitor/dagRuns'
    entry = '/taskInstances/finalize_result/xcomEntries/return_value'
    window = {'start': '2026-12-15T00:00:00Z', 'end': '2026-12-19T00:00:00Z', 'rows': 8}
    report = {'schema_version': 1, 'model_version': '1', 'current': window,
              'baseline': {'start': '2026-12-11T00:00:00Z', 'end': '2026-12-15T00:00:00Z', 'rows': 8},
              'distribution': [{'field': 'risk_score', 'method': 'psi', 'value': 0.3, 'threshold': 0.1,
                                'state': 'drifted', 'level': 'action'}],
              'recall_trend': [{'window': window, 'confirmed_rows': 0, 'confirmed_fraud': 0, 'recall_at_71': None,
                                'recall_at_81': None, 'state': 'label_pending'}]}

    def start(body):
        run = {'dag_run_id': body['dag_run_id'], 'state': 'queued', 'conf': body['conf']}
        runs[run['dag_run_id']] = run
        api.airflow['GET', f"{dag_path}/dagRuns/{run['dag_run_id']}"] = run
        return run

    with Recorder(sessions=True) as api:
        sign_in(api)
        api.pay('labelled', 60)
        api.pay('unlabelled', 60)
        with api.engine.begin() as db:
            db.execute(insert(api.tables.tables['fraud_labels']).values(
                transaction_id=1, is_fraud=1, labeled_at=datetime(2026, 12, 11, 9)))
        key, path = 'a' * 32, '/admin/retraining/requests'
        request = {'selected_transaction_ids': [1, 1], 'reason': ' 확정 검토 '}

        def submit(fields=(), key=key):
            api.call('POST', path, {'Idempotency-Key': key}, json={**request, **dict(fields)})

        submit()
        api.airflow['POST', '/auth/token'] = {'access_token': ''}
        submit()
        api.airflow['POST', '/auth/token'] = {'access_token': 'token'}
        api.airflow['GET', dag_path] = lambda _: dict(dag)
        submit({'selected_transaction_ids': [2]})
        submit({'selected_transaction_ids': []})
        submit()
        dag['is_paused'] = False
        api.airflow['POST', dag_path + '/dagRuns'] = 500
        submit()
        api.airflow['POST', dag_path + '/dagRuns'] = start
        submit()
        submit()
        submit({'reason': 'other'})
        api.airflow['GET', dag_path + '/dagRuns?limit=20&order_by=-id&run_id_pattern=fraudops-review-%25'] = lambda _: {
            'dag_runs': [*runs.values(), {'dag_run_id': 'manual__1', 'state': 'success'}]}
        api.call('GET', path)
        api.call('GET', f'{path}/{key}')
        api.call('GET', f"{path}/{'b' * 32}")
        api.call('GET', f'{path}/..invalid')
        run = runs[f'fraudops-review-{key}']
        run['state'] = 'success'
        result_path = f'{dag_path}/dagRuns/fraudops-review-{key}{entry}'
        comparison = {'selected': 'lightgbm', 'evaluation_rows': 10}
        for value in (404, {'value': None}, {'value': 'not json'}, {'value': {'state': 'skipped', 'comparison': {}}},
                      {'value': json.dumps({'state': 'completed', 'comparison': comparison,
                                            'comparison_context': {'data_source': 'mysql'}})},
                      {'value': {'state': 'completed', 'comparison': comparison, 'comparison_context': 'x',
                                 'counts': {'n': 1}}}):
            api.airflow['GET', result_path] = value
            api.call('GET', f'{path}/{key}')

        drift = '/admin/monitoring/drift'
        api.call('GET', drift)
        listing = drift_path + '?limit=10&order_by=-id'
        api.airflow['GET', listing] = {'dag_runs': []}
        api.call('GET', drift)
        api.airflow['GET', listing] = {'dag_runs': [{'dag_run_id': 'failed', 'state': 'failed'},
                                                    {'dag_run_id': 'empty', 'state': 'success'},
                                                    {'dag_run_id': 'scheduled__2026+00:00', 'state': 'success'}]}
        final = drift_path + '/scheduled__2026%2B00%3A00' + entry
        for value in ({'value': report}, {'value': json.dumps(report)}, {'value': {**report, 'schema_version': 2}},
                      {'value': {**report, 'current': report['baseline']}}):
            api.airflow['GET', final] = value
            api.call('GET', drift)
        for answer in (URLError('down'), TimeoutError(), 302, b'[]', b'not json'):
            api.airflow['GET', listing] = answer
            api.call('GET', drift)
        return api.result()


def model_scoring():
    """MLflowScorer around a stub predictor: which result each failure becomes, and what the admin sees."""
    from ml.serving import predictor as serving

    import numpy as np

    records = []
    scorer = component('MLflowScorer')('http://registry.test', '.', timeout=0.4, pinned_version='7')
    answers = {'value': 0.42}

    def predict_proba(_inputs):
        if isinstance(answers['value'], Exception):
            raise answers['value']
        if callable(answers['value']):
            answers['value']()
        return np.array([[0, answers['value']]], dtype=object)

    stub = SimpleNamespace(
        model=SimpleNamespace(predict_proba=predict_proba, feature_name_=['a']), schema={}, model_version='7',
        fb=SimpleNamespace(feature_names=['a'], transform=lambda frame: frame, cat_maps={'id_31': {'known': 0}},
                           freq_maps={}),
        meta={'algorithm': 'lightgbm', 'trained_at': '2026-12-01', 'valid_metrics': {'pr_auc': 0.6},
              'fixed_validation_set': 'valid'}, self_check=lambda: {'model_version': '7'})

    def note(name, score):
        records.append([name, str(score.value), score.version, score.reason, list(score.review_reasons)])

    import pandas as pd
    with patch.object(serving.FraudPredictor, 'load', side_effect=OSError('missing')):
        note('load failed', scorer.score(Decimal(10), {}))
    with patch.object(serving.FraudPredictor, 'load', return_value=stub), \
            patch.object(serving, 'to_frame', lambda rows, _schema: pd.DataFrame(rows)):
        note('currency', scorer.score(Decimal(10), {}, currency='KRW'))
        note('scored', scorer.score(Decimal(10), {'id_31': 'known'}))
        note('new category', scorer.score(Decimal(10), {'id_31': 'other'}))
        for name, value in (('nan', float('nan')), ('outside', 1.2), ('error', ValueError('x')), ('low', 0.0)):
            answers['value'] = value
            note(name, scorer.score(Decimal(10), {}))
        finish = Event()
        answers['value'] = finish.wait
        note('timeout', scorer.score(Decimal(10), {}))
        note('busy', scorer.score(Decimal(10), {}))
        finish.set()
        scorer.worker.submit(lambda: None).result()
        answers['value'] = 0.0
        stub.fb.cat_maps = None
        note('review failed', scorer.score(Decimal(10), {'id_31': 'other'}))
    stub.model.feature_name_ = ['b']
    other = component('MLflowScorer')('http://registry.test', '.', pinned_version='7')
    with patch.object(serving.FraudPredictor, 'load', return_value=stub):
        note('contract differs', other.score(Decimal(10), {}))
    records.append(['unloaded', str(other.predictor)])
    with patch('mlflow.MlflowClient', side_effect=ConnectionError('down')), patch('mlflow.set_tracking_uri'):
        info = scorer.model_info()
    info['serving']['instance'] = '<host>'
    records.append(['info', info])
    scorer.close()
    other.close()
    note('closed', scorer.score(Decimal(10), {}))
    errors = []
    for timeout in (0, float('inf')):
        try:
            component('MLflowScorer')('x', '.', timeout=timeout)
        except ValueError as error:
            errors.append(str(error))
    return {'scores': records, 'errors': errors}


def model_rollout():
    """Every way a promotion or rollback can end, with the calls made to Kubernetes and MLflow."""
    advance, release_error = component('advance'), component('ReleaseError')
    requests_module = import_module(component('TransitionRequest').__module__)

    class MissingAlias(Exception):
        error_code = 'RESOURCE_DOES_NOT_EXIST'

    class Outside:
        """Kubernetes and the MLflow registry; `broken` names the call that fails and its error."""

        def __init__(self, live='1', champion='1', broken=(), candidate=('2', 'READY', {'fraudops_run_key': 'x'})):
            self.live, self.aliases = live, {'champion': champion, 'challenger': candidate}
            self.broken, self.calls = dict(broken), []

        def call(self, *details):
            self.calls.append([str(part) for part in details])
            error = self.broken.pop(' '.join(self.calls[-1]), None)
            if callable(error):
                error = error()
            if error is not None:
                raise error

        def request(self):
            return self.live

        version = staticmethod(lambda data: data)

        def verified(self, data, version):
            self.call('verified', version)
            return data == version

        def roll(self, expected, target):
            self.call('roll', expected, target)
            self.live = target

        def wait(self, target):
            self.call('wait', target)

        def get_model_version_by_alias(self, name, alias):
            self.call('alias', name, alias)
            found = self.aliases[alias]
            if found is None:
                raise MissingAlias()
            version, status, tags = found if isinstance(found, tuple) else (found, 'READY', {})
            return SimpleNamespace(version=version, status=status, tags=tags)

        def set_registered_model_alias(self, name, alias, version):
            self.call('set', name, alias, version)
            self.aliases[alias] = version

    cases = {
        'applied': Outside(), 'alias already moved': Outside(), 'not running': Outside(live='3'),
        'other champion': Outside(champion='3'), 'no candidate': Outside(candidate=None),
        'other candidate': Outside(candidate=('4', 'READY', {'fraudops_run_key': 'x'})),
        'candidate pending': Outside(candidate=('2', 'PENDING', {'fraudops_run_key': 'x'})),
        'candidate by hand': Outside(candidate=('2', 'READY', {})),
        'registry down': Outside(broken={'alias fraud-model challenger': ConnectionError()}),
        'rollout fails': Outside(broken={'wait 2': release_error('rollout_timeout')}),
        'rollout breaks': Outside(broken={'roll 1 2': OSError()}),
        'alias not written': Outside(broken={'set fraud-model champion 2': OSError()}),
        'recovery fails': Outside(broken={'wait 2': release_error('rollout_timeout'), 'roll 2 1': OSError()}),
        'other alias meanwhile': Outside(), 'nothing to roll back to': Outside(),
    }
    cases['other alias meanwhile'].broken = {
        'wait 2': lambda: cases['other alias meanwhile'].aliases.update(champion='9')}
    cases['alias already moved'].broken = {'wait 2': lambda: cases['alias already moved'].aliases.update(champion='2')}
    found = {}
    for name, outside in cases.items():
        engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
        component('schema').create_all(engine)
        rollback = name == 'nothing to roll back to'
        requests = [requests_module.TransitionRequest(
            action='rollback' if rollback else 'promote', expected_version='1',
            target_version=None if rollback else '2', reason='r')]
        if name == 'applied':
            requests.append(requests_module.TransitionRequest(action='rollback', expected_version='2', reason='back'))
        steps = []
        for number, request in enumerate(requests):
            requests_module.submit(engine, f'{number}' * 32, 'operator', request)
            for _ in range(2):
                with engine.connect() as db:
                    pending = requests_module.next_transition(db)
                    if pending is None:
                        continue
                    try:
                        advance(db, pending, outside, outside)
                    except Exception as error:
                        steps.append([type(error).__name__, str(error)])
        with engine.connect() as db:
            rows = [{key: value for key, value in row.items() if key not in {'requested_at', 'finished_at'}}
                    | {'finished': row['finished_at'] is not None} for row in requests_module.history(db)]
        found[name] = {'calls': outside.calls, 'errors': steps, 'live': outside.live,
                       'champion': outside.aliases['champion'], 'rows': sorted(rows, key=lambda row: row['id'])}
    return found


def configuration_errors():
    """What an operator sees when a setting is missing or wrong."""
    found = []
    for settings in ({'FRAUDOPS_AUTH_METHOD': 'OTHER'},
                     {'FRAUDOPS_AUTH_METHOD': 'EMAIL_OTP', 'FRAUDOPS_EMAIL_DEMO_TOKEN': 'short'},
                     {'FRAUDOPS_AUTH_METHOD': 'EMAIL_OTP', 'FRAUDOPS_EMAIL_DEMO_ADDRESS': 'bad address'},
                     {'FRAUDOPS_AUTH_METHOD': 'PASSKEY', 'FRAUDOPS_PASSKEY_DEMO_TOKEN': 'has space ' * 5},
                     {'FRAUDOPS_AUTH_METHOD': 'PASSKEY', 'FRAUDOPS_PASSKEY_ORIGIN': 'http://example.com'}):
        try:
            with Recorder(settings):
                found.append([settings, None])
        except Exception as error:
            found.append([settings, type(error).__name__, str(error)])
    send = component('send_mail')
    for settings, message in (({'FRAUDOPS_SMTP_HOST': ' '}, {}), ({'FRAUDOPS_SMTP_PORT': '0'}, {}),
                              ({'FRAUDOPS_SMTP_FROM': 'x'}, {}), ({}, {'to': 'bad'}), ({}, {'subject': 'a\nb'})):
        with patch.dict(os.environ, {**ENVIRONMENT, **settings}), patch.object(smtplib, 'SMTP_SSL') as server:
            try:
                send(**{'to': 'to@example.test', 'subject': 's', 'body': 'b', **message})
            except OSError as error:
                found.append([settings, message, type(error).__name__, str(error), server.called])
    return found


def demo_server():
    """The command-line server for the frontend team: refused arguments and what it starts."""
    from backend import frontend_demo

    keys = {'FRAUDOPS_PG_KEY': 'pg-key', 'FRAUDOPS_ADMIN_KEY': 'admin-key',
            'FRAUDOPS_LAN_ADMIN_PASSWORD': 'lan-password'}
    lan = ['--lan-host', '192.168.0.35']
    found = []

    def run(app, **options):
        with TestClient(app) as http:
            login = http.post('/admin/login', json={'username': 'fraudops', 'password': 'lan-password'},
                              headers={'Origin': 'http://screen.test'})
            payment = http.post('/transactions', headers={**PG, 'Idempotency-Key': 'demo'},
                                json={'amount': 60, 'currency': 'USD'})
        found[-1] += [options, login.status_code, payment.status_code, payment.json()['reason']]

    for arguments, settings in (
            ([], {}), (['--port', '8020'], {}), (['--mysql'], {}), (['--model-bundle', 'x'], {}), (lan, {}),
            ([*lan, '--mock-score', '--frontend-origin', 'http://screen.test'], {}),
            ([*lan, '--mock-score', '--mysql'], {}),
            (['--lan-host', '8.8.8.8', '--mock-score'], {}), ([*lan, '--model-bundle', '/nonexistent'], {}),
            ([], {'FRAUDOPS_PG_KEY': ''}), ([], {'FRAUDOPS_ADMIN_KEY': ''})):
        found.append([arguments, settings])
        errors = io.StringIO()
        with patch.dict(os.environ, {**ENVIRONMENT, **keys, **settings}), patch('sys.argv', ['demo', *arguments]), \
                patch('uvicorn.run', run), redirect_stderr(errors):
            try:
                frontend_demo.main()
            except SystemExit as error:
                found[-1] += [error.code, errors.getvalue().strip().splitlines()[-1]]
    return found


def routes(app):
    """Method, path, parameters and answers of every route, from the OpenAPI document."""
    return {f'{method.upper()} {path}': {
        'parameters': sorted([item['in'], item['name'], item['required']] for item in operation.get('parameters', ())),
        'body': bool(operation.get('requestBody')), 'answers': sorted(operation['responses'])}
        for path, methods in app.openapi()['paths'].items() for method, operation in methods.items()}


SCENARIOS = (payments, mock_pass, administration, email_checkout, passkey_checkout, admin_sessions, airflow_requests)


def record_backend(*, detailed=False):
    """detailed adds what also changes with library versions: SQL text, validation messages, the OpenAPI document."""
    level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with patch.dict(os.environ, ENVIRONMENT):
            behavior = {scenario.__name__: scenario() for scenario in SCENARIOS}
            behavior['model_scoring'] = model_scoring()
            behavior['model_rollout'] = model_rollout()
            behavior['configuration_errors'] = configuration_errors()
            behavior['demo_server'] = demo_server()
            with Recorder(sessions=True) as api:
                behavior['routes'] = routes(api.app)
                if detailed:
                    behavior['openapi'] = api.app.openapi()
    finally:
        logging.disable(level)
    if not detailed:
        for name in (scenario.__name__ for scenario in SCENARIOS):
            behavior[name].pop('sql')
            for entry in behavior[name]['log']:
                if entry.get('status') == 422 and isinstance(entry['body']['detail'], list):
                    entry['body']['detail'] = [[problem['type'], problem['loc']] for problem in entry['body']['detail']]
    return json.loads(json.dumps(behavior, default=str))
