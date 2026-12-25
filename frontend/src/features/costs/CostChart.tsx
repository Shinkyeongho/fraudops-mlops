import type { ThresholdRow } from '../../data/backtestResults';
import { dollars } from '../../shared/format';
import { CANDIDATE, V1, indexOf, points } from './costs';

/** 임계값별 예상 비용 선 그래프 */
export function CostChart({ cost, pick }: { cost: (row: ThresholdRow) => number; pick: number }) {
  const W = 640,
    H = 220,
    L = 64,
    R = 16,
    T = 14,
    B = 34;
  const all = [...V1, ...CANDIDATE].map(cost),
    lo = Math.min(...all),
    hi = Math.max(...all);
  const y0 = Math.floor((lo - 15000) / 50000) * 50000,
    y1 = Math.ceil(hi / 50000) * 50000;
  const x = (t: number) => L + ((t - 0.1) / 0.8) * (W - L - R),
    y = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const ticks = Array.from({ length: 5 }, (_, i) => y0 + (i * (y1 - y0)) / 4);
  const line = (rows: ThresholdRow[]) => rows.map(r => x(r.threshold) + ',' + y(cost(r))).join(' ');
  const best = (rows: ThresholdRow[]) => rows.reduce((a, r) => (cost(r) < cost(a) ? r : a));
  const selected = indexOf(pick);
  return (
    <svg
      className="me-chart"
      viewBox={`0 0 ${W} ${H}`}
      role="img"
      aria-label={`임계값별 예상 비용, ${points(pick)} 선택. 기존 ${dollars(cost(V1[selected]))}, 후보 ${dollars(cost(CANDIDATE[selected]))}`}
    >
      {ticks.map(v => (
        <g key={v}>
          <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className="grid" />
          <text x={L - 8} y={y(v) + 4} textAnchor="end">
            ${v / 1000}k
          </text>
        </g>
      ))}
      {V1.map(({ threshold: t }) => (
        <text key={t} x={x(t)} y={H - B + 15} textAnchor="middle" className={pick === t ? 'bt' : ''}>
          {points(t)}
        </text>
      ))}
      <line x1={x(pick)} x2={x(pick)} y1={T} y2={H - B} className="band on" />
      <text x={W - R} y={H - 4} textAnchor="end">
        임계값
      </text>
      <polyline points={line(V1)} className="v1" />
      <polyline points={line(CANDIDATE)} className="cand" />
      {[
        [V1, 'v1'],
        [CANDIDATE, 'cand'],
      ].map(([rows, c]) => {
        const b = best(rows as ThresholdRow[]);
        return <circle key={c as string} cx={x(b.threshold)} cy={y(cost(b))} r={5} className={'min ' + c} />;
      })}
      {[V1, CANDIDATE].map((rows, i) => (
        <circle
          key={i}
          cx={x(pick)}
          cy={y(cost(rows[selected]))}
          r={3.8}
          fill={i ? 'var(--o-brand)' : 'var(--o-ink2)'}
          stroke="var(--o-panel)"
          strokeWidth={1}
        />
      ))}
    </svg>
  );
}
