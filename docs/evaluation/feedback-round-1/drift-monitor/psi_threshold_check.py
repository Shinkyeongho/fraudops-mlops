"""PSI 판정 기준 점검: 감시 DAG의 psi() 그대로, 변화 없음·변화 있음일 때 PSI가 어떻게 나오는지 모의 실험.

- 변화 없음(귀무): 기준·비교 구간을 같은 분포에서 뽑는다. 기준 구간 분위수로 구간을 나누므로
  연속 분포라면 결과가 분포 모양과 무관하다(순위만 사용). 그래서 표준정규로 충분하다.
- 변화 있음: 비교 구간 평균을 표준편차의 1/4, 1/2만큼 옮긴다(Yurdakul·Naranjo 2020 표 4와 같은 설정).
- 이론값: 변화가 없을 때 PSI ≈ (1/n + 1/m)·χ²(B−1), 평균 (B−1)(1/n + 1/m) (같은 논문 정리 3.3·4절).

사용(저장소 루트): python docs/evaluation/feedback-round-1/drift-monitor/psi_threshold_check.py airflow/dags \
      docs/evaluation/feedback-round-1/drift-monitor/psi-threshold-check.json   (NumPy·SciPy, 약 30초)
"""
import json
import sys
from pathlib import Path

import numpy as np
from scipy import stats

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))  # airflow/dags
from fraudops_pipeline.monitoring.drift_report import psi  # noqa: E402

B = 10
rng = np.random.default_rng(20261221)


def simulate(n, m, shift, reps):
    values = np.empty(reps)
    for i in range(reps):
        values[i] = psi(rng.standard_normal(n), rng.standard_normal(m) + shift)
    return values


def population_psi(shift):
    """표본 잡음 없이(무한 표본) 표준정규 10분위 구간에서 평균이 shift만큼 옮겨졌을 때의 PSI."""
    edges = np.r_[-np.inf, stats.norm.ppf(np.arange(1, B) / B), np.inf]
    base = np.diff(stats.norm.cdf(edges))
    cur = np.diff(stats.norm.cdf(edges - shift))
    return float(np.sum((cur - base) * np.log(cur / base)))


cases = []
for n, m, reps in [(16, 100, 20000), (100, 100, 20000), (400, 400, 20000), (1000, 1000, 20000), (5000, 1000, 5000)]:
    scale = 1 / n + 1 / m
    row = {'baseline_rows': n, 'current_rows': m, 'repetitions': reps,
           'theory_mean': (B - 1) * scale,
           'theory_critical_95': float(stats.chi2.ppf(0.95, B - 1) * scale),
           'theory_critical_99_5': float(stats.chi2.ppf(0.995, B - 1) * scale)}
    for shift in (0.0, 0.25, 0.5):
        v = simulate(n, m, shift, reps)
        key = {0.0: 'no_change', 0.25: 'shift_quarter_sd', 0.5: 'shift_half_sd'}[shift]
        row[key] = {'mean': float(v.mean()), 'p95': float(np.quantile(v, 0.95)),
                    'p99_5': float(np.quantile(v, 0.995)),
                    'rate_at_or_above_0_10': float((v >= 0.10).mean()),
                    'rate_at_or_above_0_25': float((v >= 0.25).mean())}
    cases.append(row)
    print(json.dumps(row, ensure_ascii=False))

anchors = {f'{s:.2f}_sd': population_psi(s) for s in (0.1, 0.2, 0.25, 0.3, 0.32, 0.4, 0.5, 0.6)}
print(json.dumps(anchors))
out = {'bins': B, 'seed': 20261221, 'function': 'airflow/dags/fraudops_pipeline/monitoring/drift_report.py psi()',
       'cases': cases, 'population_psi_by_mean_shift': anchors}
Path(sys.argv[2]).write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
