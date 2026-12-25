"""Payment score policy (signal/auth/block points) fixed once for each retraining run.

The backend keeps the policy in score_policies (database/015_score_policies.sql). Rows are only
appended and the row with the largest id is current; its version is v<id>-<signal>-<auth>-<block>
(backend/score_policy.py). A retraining run reads it once when it starts and keeps the answer in a
file, so retries and later tasks compare with the same points even if an administrator changes the
policy during the run (서정길 2nd request 12-21, item 1).

Where the policy comes from:
- database: FRAUDOPS_DB_HOST is set. The database is the only source, so a request may not pass its
  own points, and a read failure fails the run instead of quietly using other points.
- input: no database, and the run passes {"signal", "auth", "block"} (DAG conf score_policy, --policy).
- default: no database and no input. DEFAULT_POINTS is used and the result says so.
"""

import json
import os
from pathlib import Path

POINT_NAMES = ('signal', 'auth', 'block')
# Only for runs without a database and without an input policy (request item 1). The database's
# first row holds the same points; tests check this copy against ml/config.py POLICY_BANDS.
DEFAULT_POINTS = {'signal': 51, 'auth': 71, 'block': 81}
SOURCES = ('database', 'input', 'default')


def normalize_policy(value, source):
    """Validate points and return {'policy_version', 'signal', 'auth', 'block', 'source', 'policy_id'}."""
    if source not in SOURCES:
        raise ValueError(f'Unknown score policy source: {source}')
    if not isinstance(value, dict):
        raise ValueError('score_policy must be an object with signal, auth and block')
    allowed = {*POINT_NAMES, 'policy_version', 'policy_id', 'source'}
    if set(value) - allowed or not set(POINT_NAMES) <= set(value):
        raise ValueError(f'score_policy requires {list(POINT_NAMES)} and may add policy_version')
    points = {}
    for name in POINT_NAMES:
        point = value[name]
        # bool is an int subclass; True must not pass as 1 point.
        if type(point) is not int or not 1 <= point <= 100:
            raise ValueError(f'score_policy.{name} must be an integer from 1 to 100')
        points[name] = point
    if not points['signal'] < points['auth'] < points['block']:
        raise ValueError('score_policy requires signal < auth < block')
    version = value.get('policy_version')
    if version is None:
        prefix = {'database': f"v{value.get('policy_id')}", 'input': 'input', 'default': 'default'}[source]
        version = f"{prefix}-{points['signal']}-{points['auth']}-{points['block']}"
    if not isinstance(version, str) or not version.strip() or len(version) > 64:
        raise ValueError('policy_version must be a nonempty string of at most 64 characters')
    policy_id = value.get('policy_id')
    if policy_id is not None and (type(policy_id) is not int or policy_id < 1):
        raise ValueError('policy_id must be a positive integer')
    return {'policy_version': version, **points, 'source': source, 'policy_id': policy_id}


def default_policy():
    return normalize_policy(DEFAULT_POINTS, 'default')


def policy_bands(policy):
    """Convert points to the band starts that ml/training/evaluate.py score_band and policy_metrics take."""
    return {'normal': 0.0, 'risk_signal': policy['signal'] / 100,
            'step_up_auth': policy['auth'] / 100, 'block': policy['block'] / 100}


def database_connection():
    import pymysql

    return pymysql.connect(host=os.environ['FRAUDOPS_DB_HOST'], port=int(os.getenv('FRAUDOPS_DB_PORT', '3306')),
                           user=os.environ['FRAUDOPS_DB_USER'], password=os.environ['FRAUDOPS_DB_PASSWORD'],
                           database=os.getenv('FRAUDOPS_DB_NAME', 'fraudops'), charset='utf8mb4',
                           connect_timeout=10, read_timeout=30)


def read_database_policy(connect=database_connection):
    """Read the current row once. The query is the one in backend/docs/score-policy.md (Airflow needs SELECT)."""
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute('SELECT id, `signal`, auth, block FROM score_policies ORDER BY id DESC LIMIT 1')
            row = cursor.fetchone()
    if row is None:
        raise ValueError('score_policies has no current policy row')
    policy_id, signal, auth, block = (int(value) for value in row)
    return normalize_policy({'policy_id': policy_id, 'signal': signal, 'auth': auth, 'block': block}, 'database')


def database_reader():
    return read_database_policy if os.getenv('FRAUDOPS_DB_HOST') else None


def resolve_policy(requested=None, *, reader=None):
    """Read the policy for a new run: database, then input, then the default points."""
    reader = reader or database_reader()
    if reader is not None:
        if requested is not None:
            raise ValueError('This environment reads the score policy from the database; remove score_policy')
        return reader()
    if requested is not None:
        return normalize_policy(requested, 'input')
    return default_policy()


def current_policy(fallback, *, reader=None):
    """The policy in force now: the database when configured, otherwise the run's own policy."""
    reader = reader or database_reader()
    return reader() if reader is not None else fallback


def same_policy(first, second):
    if first is None or second is None:
        return False
    return all(first.get(key) == second.get(key) for key in ('policy_version', *POINT_NAMES))


def policy_change(compared, current):
    """None when a comparison's policy is still current, otherwise both versions (request item 5)."""
    if same_policy(compared, current):
        return None
    return {'compared_policy_version': compared.get('policy_version') if compared else None,
            'current_policy_version': current.get('policy_version') if current else None}


def same_contract(stored, contract):
    """Request contracts written before this change have no score_policy; the first new run adds it."""
    if 'score_policy' not in stored:
        contract = {key: value for key, value in contract.items() if key != 'score_policy'}
    return stored == contract


def fix_run_policy(path, requested=None, *, reader=None):
    """Return the policy already fixed at path, or resolve it now and write it there once."""
    path = Path(path)
    if path.exists():
        stored = json.loads(path.read_text(encoding='utf-8'))
        policy = normalize_policy({key: value for key, value in stored.items() if key != 'source'},
                                  stored['source'])
        if requested is not None and not same_policy(normalize_policy(requested, 'input'), policy):
            raise ValueError('score_policy differs from the policy already fixed for this run')
        return policy
    policy = resolve_policy(requested, reader=reader)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(policy, indent=2), encoding='utf-8')
    temporary.replace(path)
    return policy


def policy_arguments(parser):
    parser.add_argument('--policy', nargs=3, type=int, metavar=('SIGNAL', 'AUTH', 'BLOCK'),
                        help='Score points when no database is configured (default 51 71 81)')
    parser.add_argument('--policy-version', help='Version label for --policy')


def policy_from_arguments(args):
    if args.policy is None:
        if args.policy_version is not None:
            raise ValueError('--policy-version needs --policy')
        return resolve_policy()
    requested = dict(zip(POINT_NAMES, args.policy))
    if args.policy_version is not None:
        requested['policy_version'] = args.policy_version
    return resolve_policy(requested)
