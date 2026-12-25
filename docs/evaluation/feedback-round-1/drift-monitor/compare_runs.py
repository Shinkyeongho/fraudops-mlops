"""DAG 결과(XCom return_value)를 독립 기대값과 백엔드 응답 모델로 대조한다.
사용: python compare_runs.py <airflow.db> <expected.json> <backend 루트> <out.json>"""
import json
import sqlite3
import sys

sys.path.insert(0, sys.argv[3])
from backend.admin.drift_report import DriftReport  # noqa: E402

BANDS = ('normal', 'risk_signal', 'step_up_auth', 'block')

db = sqlite3.connect(sys.argv[1])
rows = db.execute("""SELECT x.run_id, x.value FROM xcom x
                     WHERE x.dag_id = 'fraudops_drift_monitor' AND x.task_id = 'finalize_result' AND x.key = 'return_value'
                     ORDER BY x.run_id""").fetchall()
expected = json.load(open(sys.argv[2]))['expected']
if len(rows) != len(expected):
    sys.exit(f'Expected {len(expected)} finished runs with a result, found {len(rows)}')
checks, results = [], {}
for (run_id, raw), name in zip(rows, ('A_integration_test', 'B_monitoring')):
    value = json.loads(raw)
    report = json.loads(value) if isinstance(value, str) else value
    DriftReport.model_validate(report)  # raises if the backend would refuse it
    want = expected[name]
    psi = {d['field']: d for d in report['distribution']}
    pairs = [('model_version', report['model_version'], want['model_version']),
             ('baseline_rows', report['baseline']['rows'], want['baseline_rows']),
             ('current_rows', report['current']['rows'], want['current_rows']),
             ('transaction_amount_psi', psi['transaction_amount']['value'], round(want['transaction_amount_psi'], 6)),
             ('risk_score_psi', psi['risk_score']['value'], round(want['risk_score_psi'], 6)),
             ('decision_band_psi', psi['decision_band']['value'], round(want['decision_band_psi'], 6)),
             ('no_change_psi', psi['risk_score']['no_change_psi'], round(want['no_change_psi'], 6)),
             ('baseline_band_shares', [report['decision_band_rates']['baseline'][b] for b in BANDS],
              want['baseline_band_shares']),
             ('current_band_shares', [report['decision_band_rates']['current'][b] for b in BANDS],
              want['current_band_shares'])]
    if 'recall_at_71' in want:
        point = report['recall_trend'][0]
        pairs += [('confirmed_fraud', point['confirmed_fraud'], want['confirmed_fraud']),
                  ('recall_at_71', point['recall_at_71'], want['recall_at_71']),
                  ('recall_at_81', point['recall_at_81'], want['recall_at_81'])]
    for field, got, exp in pairs:
        same = got == exp if not isinstance(exp, float) else abs(got - exp) < 1e-9
        checks.append({'run': name, 'dag_run_id': run_id, 'field': field, 'dag': got, 'independent': exp, 'match': same})
    results[name] = {'dag_run_id': run_id, 'backend_model': 'DriftReport.model_validate passed', 'report': report}
out = {'checks': checks, 'all_match': all(c['match'] for c in checks), 'runs': results}
json.dump(out, open(sys.argv[4], 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
for c in checks:
    print(f"{c['run']:<20} {c['field']:<24} dag={c['dag']!s:<22} independent={c['independent']!s:<22} {'OK' if c['match'] else 'DIFF'}")
print('all_match', out['all_match'])
