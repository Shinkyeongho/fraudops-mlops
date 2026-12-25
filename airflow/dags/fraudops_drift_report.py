"""Aggregate drift report for one serving model: amount, score and payment-band PSI, recall once labels exist.

Contract: docs/drift-monitoring-handoff.md (finalize_result return value, schema_version 1) and the
backend model in backend/drift.py. The report holds counts and aggregates only, never transaction
rows, features or labels of individual transactions.

Rules
- Rows: transactions created in [start, end) (UTC) joined with the first prediction of the chosen
  numeric model version that has a risk score. Scores of different versions are never pooled.
- PSI: bins are the deciles of the baseline window (edges -inf/+inf at both ends), each bin count gets
  +0.5 so an empty bin does not divide by zero, PSI = sum((cur - base) * ln(cur / base)). This is the
  method of the fixed backtest (docs/evaluation/kyeongho-challenger-monitoring/drift_backtest.py).
- Windows: the current window is always 7 days (ML owner, 2026-12-21); the baseline may be longer
  and is fixed for scheduled runs (FRAUDOPS_DRIFT_BASELINE_START/END).
- Payment bands: PSI over the run's policy bands (normal, risk signal, step-up auth, block), the
  classic score-band use of PSI. Decile PSI barely moves when only the top 2% grows, so this entry
  and the band rates (decision_band_rates) show changes in the share blocked or sent to auth.
- Judgment (docs/evaluation/feedback-round-1/drift-monitor/README.md): both windows need at least
  minimum_rows (1,000) rows of the model. Then PSI >= 0.10 is "drifted" (화면: 변화 감지) and the extra
  field level says how large: within (< 0.10), caution (0.10 to < 0.25), action (>= 0.25).
- Fewer rows: state insufficient_data ("판정 보류"). A monitoring run reports no value because noise alone
  can pass 0.25 at that size; an integration_test run reports the value with the PSI expected from
  noise (no_change_psi, Yurdakul and Naranjo 2020) so the pipeline can be checked end to end.
- Recall: confirmed frauds (allowed label source, labeled before the run) scored at or above the run's
  auth / block points. The field names recall_at_71 / recall_at_81 are the backend's; the points used
  are recorded in score_policy.
"""

from datetime import datetime, timedelta, timezone
import math

import numpy as np
import pandas as pd

SCHEMA_VERSION = 1
DEFAULT_MINIMUM_ROWS = 1000          # per window and model; below it noise can reach the threshold
PSI_CAUTION = 0.10                   # contract threshold: drifted at or above (변화 감지)
PSI_ACTION = 0.25                    # extra level 'action': review for retraining
DEFAULT_MINIMUM_RECALL_FRAUD = 200   # same as the retraining evaluation minimum (standard error ~3.5%p)
COMPARISON_DAYS = 7                  # current window length (ML owner, 2026-12-21)
BANDS = ('normal', 'risk_signal', 'step_up_auth', 'block')
BASIS = 'docs/evaluation/feedback-round-1/drift-monitor/README.md'
COLUMNS = ['transaction_id', 'amount', 'created_at', 'prediction_id', 'risk_score', 'model_version',
           'is_fraud', 'label_source', 'labeled_at']


def utc(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError('Window times need an explicit UTC offset')
    return stamp.tz_convert('UTC')


def iso(stamp):
    return stamp.strftime('%Y-%m-%dT%H:%M:%SZ') if stamp.microsecond == 0 else stamp.isoformat().replace('+00:00', 'Z')


def default_windows(now):
    """Two complete UTC weeks before today's midnight: baseline, then current."""
    end = pd.Timestamp(now).tz_convert('UTC').normalize()
    week = timedelta(days=COMPARISON_DAYS)
    return {'baseline': (end - 2 * week, end - week), 'current': (end - week, end)}


def read_windows(conf, now):
    windows = default_windows(now)
    for name in ('baseline', 'current'):
        start, end = conf.get(f'{name}_start'), conf.get(f'{name}_end')
        if (start is None) != (end is None):
            raise ValueError(f'Give both {name}_start and {name}_end')
        if start is not None:
            windows[name] = (utc(start), utc(end))
    for name, (start, end) in windows.items():
        if not start < end:
            raise ValueError(f'{name} window end must follow its start')
    if windows['baseline'][1] > windows['current'][0]:
        raise ValueError('Baseline and current windows must not overlap')
    start, end = windows['current']
    if end - start != timedelta(days=COMPARISON_DAYS):
        raise ValueError(f'The current window must be exactly {COMPARISON_DAYS} days')
    return windows


def first_scored_predictions(rows):
    """One row per transaction and numeric model version: the first prediction with a score."""
    rows = rows.copy()
    rows['model_version'] = rows.model_version.astype(str).str.strip()
    numeric = rows.model_version.str.fullmatch(r'[1-9][0-9]*')
    rows = rows.loc[numeric & rows.risk_score.notna()]
    rows = rows.sort_values('prediction_id').drop_duplicates(['transaction_id', 'model_version'], keep='first')
    rows['created_at'] = pd.to_datetime(rows.created_at, utc=True)
    rows['labeled_at'] = pd.to_datetime(rows.labeled_at, utc=True)
    rows['risk_score'] = rows.risk_score.astype(float)
    rows['amount'] = rows.amount.astype(float)
    if not (np.isfinite(rows.risk_score) & rows.risk_score.between(0, 1)).all():
        raise ValueError('Stored risk scores must be between zero and one')
    if not (np.isfinite(rows.amount) & rows.amount.ge(0)).all():
        raise ValueError('Stored amounts must be finite and nonnegative')
    return rows


def choose_model_version(rows, window, requested=None):
    if requested is not None:
        requested = str(requested).strip()
        if not (requested.isascii() and requested.isdecimal() and int(requested) > 0):
            raise ValueError('model_version must be a positive model number')
        return requested
    start, end = window
    current = rows.loc[rows.created_at.ge(start) & rows.created_at.lt(end)]
    if current.empty:
        raise ValueError('No scored transactions in the current window; pass model_version')
    counts = current.model_version.value_counts()
    # Most scored rows first; a tie goes to the newer model number.
    return max(counts.index, key=lambda version: (counts[version], int(version)))


def proportions(values, edges):
    counts = np.histogram(values, bins=edges)[0]
    return (counts + 0.5) / (counts.sum() + 0.5 * len(counts))


def bin_edges(baseline):
    """Baseline deciles as internal edges; repeated values can merge bins."""
    return np.r_[-np.inf, np.unique(np.quantile(baseline, np.arange(1, 10) / 10)), np.inf]


def band_edges(policy):
    """Payment bands of the run's policy; a score equal to a point belongs to the higher band."""
    return np.array([-np.inf, policy['signal'] / 100, policy['auth'] / 100, policy['block'] / 100, np.inf])


def band_rates(scores, policy):
    counts = np.histogram(scores, bins=band_edges(policy))[0]
    return {'rows': int(counts.sum()), **{band: round(float(count / counts.sum()), 6) for band, count in zip(BANDS, counts)}}


def psi(baseline, current, edges=None):
    edges = bin_edges(baseline) if edges is None else edges
    base, cur = proportions(baseline, edges), proportions(current, edges)
    return float(np.sum((cur - base) * np.log(cur / base)))


def no_change_psi(bins, baseline_rows, current_rows):
    """Expected PSI when nothing changed: (B - 1)(1/n + 1/m) (Yurdakul and Naranjo 2020, section 4)."""
    return (bins - 1) * (1 / baseline_rows + 1 / current_rows)


def distribution_entry(field, baseline, current, *, minimum_rows, caution, action, report_small=False, edges=None):
    entry = {'field': field, 'method': 'psi', 'value': None, 'threshold': caution, 'state': 'insufficient_data',
             'level': None, 'no_change_psi': None}
    enough = len(baseline) >= minimum_rows and len(current) >= minimum_rows
    if baseline.empty or current.empty or not (enough or report_small):
        return entry
    edges = bin_edges(baseline.to_numpy()) if edges is None else edges
    value = round(psi(baseline.to_numpy(), current.to_numpy(), edges), 6)  # judge the value that is shown
    entry.update(value=value,
                 no_change_psi=round(no_change_psi(len(edges) - 1, len(baseline), len(current)), 6))
    if enough:
        entry['state'] = 'drifted' if value >= caution else 'stable'
        entry['level'] = 'action' if value >= action else 'caution' if value >= caution else 'within'
    return entry


def recall_point(current, window, policy, label_sources, as_of, minimum_fraud):
    start, end = window
    confirmed = (current.is_fraud.isin([0, 1]) & current.labeled_at.notna() & current.labeled_at.le(as_of)
                 & current.label_source.isin(label_sources or []))
    fraud = current.loc[confirmed & current.is_fraud.eq(1)]
    point = {'window': {'start': iso(start), 'end': iso(end), 'rows': len(current)},
             'confirmed_rows': int(confirmed.sum()), 'confirmed_fraud': len(fraud),
             'recall_at_71': None, 'recall_at_81': None}
    if not point['confirmed_rows']:
        return {**point, 'state': 'label_pending'}
    if len(fraud) < minimum_fraud:
        return {**point, 'state': 'insufficient_labels'}
    scores = fraud.risk_score.to_numpy()
    return {**point, 'state': 'available',
            'recall_at_71': float((scores >= policy['auth'] / 100).mean()),
            'recall_at_81': float((scores >= policy['block'] / 100).mean())}


def build_report(rows, windows, *, policy, as_of, model_version=None, minimum_rows=DEFAULT_MINIMUM_ROWS,
                 psi_caution=PSI_CAUTION, psi_action=PSI_ACTION, label_sources=None,
                 minimum_recall_fraud=DEFAULT_MINIMUM_RECALL_FRAUD, run_purpose='monitoring'):
    if type(minimum_rows) is not int or minimum_rows < 1:
        raise ValueError('minimum_rows must be a positive integer')
    if not (math.isfinite(psi_caution) and math.isfinite(psi_action) and 0 < psi_caution < psi_action):
        raise ValueError('PSI thresholds need 0 < caution < action')
    scored = first_scored_predictions(rows)
    version = choose_model_version(scored, windows['current'], model_version)
    scored = scored.loc[scored.model_version.eq(version)]

    def window_rows(name):
        start, end = windows[name]
        return scored.loc[scored.created_at.ge(start) & scored.created_at.lt(end)]

    baseline, current = window_rows('baseline'), window_rows('current')
    small = run_purpose == 'integration_test'
    enough = len(baseline) >= minimum_rows and len(current) >= minimum_rows
    entries = [(field, baseline[column], current[column], None)
               for field, column in (('transaction_amount', 'amount'), ('risk_score', 'risk_score'))]
    entries.append(('decision_band', baseline.risk_score, current.risk_score, band_edges(policy)))
    report = {
        'schema_version': SCHEMA_VERSION,
        'model_version': version,
        'baseline': {'start': iso(windows['baseline'][0]), 'end': iso(windows['baseline'][1]), 'rows': len(baseline)},
        'current': {'start': iso(windows['current'][0]), 'end': iso(windows['current'][1]), 'rows': len(current)},
        'distribution': [
            distribution_entry(field, base, cur, minimum_rows=minimum_rows, caution=psi_caution, action=psi_action,
                               report_small=small, edges=edges)
            for field, base, cur, edges in entries
        ],
        'recall_trend': [recall_point(current, windows['current'], policy, label_sources,
                                      pd.Timestamp(as_of).tz_convert('UTC'), minimum_recall_fraud)],
        # Extra fields: kept in the DAG result for evidence; the backend model ignores them.
        'run_purpose': run_purpose,
        'psi_policy': {'caution': psi_caution, 'action': psi_action, 'minimum_rows': minimum_rows,
                       'bins': 'baseline deciles, +0.5 per bin', 'basis': BASIS},
        'minimum_recall_fraud': minimum_recall_fraud,
        # Shares of normal / risk signal / step-up auth / block at the run's policy points, same sample rule as PSI.
        'decision_band_rates': ({'points': [policy['signal'], policy['auth'], policy['block']],
                                 'baseline': band_rates(baseline.risk_score.to_numpy(), policy),
                                 'current': band_rates(current.risk_score.to_numpy(), policy)}
                                if not (baseline.empty or current.empty) and (enough or small) else None),
        'score_policy': policy,
        'measured_at': iso(pd.Timestamp(as_of).tz_convert('UTC').floor('s')),
    }
    return report


def query_rows(connection, windows):
    """Read only the columns granted to the Airflow account, for both [start, end) windows in UTC.

    The two windows are read in one query and nothing in between, so a fixed baseline months back
    does not pull every transaction since then.
    """
    def naive(stamp):
        return stamp.tz_localize(None).to_pydatetime()

    (base_start, base_end), (cur_start, cur_end) = windows['baseline'], windows['current']
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION time_zone = '+00:00'")
        cursor.execute(
            '''SELECT t.transaction_id, t.amount, t.created_at, p.prediction_id, p.risk_score, p.model_version,
                      l.is_fraud, l.label_source, l.labeled_at
               FROM transactions t
               JOIN predictions p ON p.transaction_id = t.transaction_id
               LEFT JOIN fraud_labels l ON l.transaction_id = t.transaction_id
               WHERE ((t.created_at >= %s AND t.created_at < %s) OR (t.created_at >= %s AND t.created_at < %s))
                 AND p.risk_score IS NOT NULL
               ORDER BY p.prediction_id''',
            (naive(base_start), naive(base_end), naive(cur_start), naive(cur_end)))
        return pd.DataFrame(cursor.fetchall(), columns=COLUMNS)


def now_utc():
    return datetime.now(timezone.utc)
