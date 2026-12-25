import { cents, count, dollars } from '../../shared/format';
import { DataTable } from '../../shared/tables';
import { Tag } from '../../shared/tags';
import type { ThresholdRow } from '../../data/backtestResults';
import { CostChart } from './CostChart';
import { CANDIDATE, V1, blockUnit, isPolicy, points, saving, singleCost, type Assumptions } from './costs';

/** 임계값 비교: 한 점수에서 바로 막는다면 / Cost by single blocking threshold */
export function ThresholdTab({ a, index, onPick }: { a: Assumptions; index: number; onPick: (index: number) => void }) {
  const cost = (row: ThresholdRow) => singleCost(row, a);
  const cheapest = (rows: ThresholdRow[]) => rows.reduce((x, y) => (cost(x) < cost(y) ? x : y));
  const lowest = { v1: cheapest(V1), candidate: cheapest(CANDIDATE) };
  const picked = V1[index];
  return (
    <>
      <div className="me-seg">
        {V1.map(({ threshold: t }, i) => (
          <button key={t} aria-pressed={index === i} onClick={() => onPick(i)}>
            {points(t)}
          </button>
        ))}
      </div>
      <section className="o-card">
        <div className="me-hd">
          <h2>단일 기준 실험 · 추가 인증 없이 바로 차단</h2>
          <span className="me-meta">
            <Tag kind="backtest" /> 건수·금액 × <Tag kind="assume" /> 단가
          </span>
        </div>
        <div className="me-controls">
          <span className="me-key">
            <i className="v1" />
            운영 v1 <i className="cand" />
            재학습 후보 <i className="dot" />
            비용 최저
          </span>
        </div>
        <p className="impact-pick" aria-live="polite">
          <b>{points(picked.threshold)} 이상 차단</b>기존 v1 {dollars(cost(picked))} → 후보{' '}
          {dollars(cost(CANDIDATE[index]))}
          <b>{saving(cost(picked) - cost(CANDIDATE[index]))}</b>
        </p>
        <CostChart cost={cost} pick={picked.threshold} />
        <DataTable
          label="임계값별 비용 표"
          columns={[
            '임계값',
            '놓친 사기 금액 v1 → 후보',
            '막힌 정상 v1 → 후보',
            '예상 비용 v1',
            '예상 비용 후보',
            '절감',
          ]}
        >
          {V1.map((r, i) => {
            const k = CANDIDATE[i];
            return (
              <tr
                key={r.threshold}
                className={(i === index ? 'on ' : '') + (isPolicy(r.threshold) ? 'policy' : '')}
                onClick={() => onPick(i)}
              >
                <td>{points(r.threshold)}</td>
                <td>
                  {dollars(r.missedAmount)} → {dollars(k.missedAmount)}
                </td>
                <td>
                  {count(r.blocked)} → {count(k.blocked)}
                </td>
                <td className={lowest.v1 === r ? 'me-min' : ''}>{dollars(cost(r))}</td>
                <td className={lowest.candidate === k ? 'me-min' : ''}>{dollars(cost(k))}</td>
                <td>{dollars(cost(r) - cost(k))}</td>
              </tr>
            );
          })}
        </DataTable>
        <p className="me-note">
          예상 비용 = 임계값 미만 사기 금액 × 손실률 + 임계값 이상 정상 건수 × 단가. 현재 정상 차단 건당{' '}
          {cents(blockUnit(a))} · 손실률 {a.loss}%. 71~80점은 실제로는 차단이 아니라 추가 인증이라 인증 비용과 인증을
          통과한 사기는 이 식에 없습니다. 단가는 팀 합의 전 가정값입니다.
        </p>
        <p className="me-insight">
          지금 가정에서 비용이 가장 낮은 임계값은 v1 <b>{points(lowest.v1.threshold)}</b>, 후보{' '}
          <b>{points(lowest.candidate.threshold)}</b>
          입니다(표의 9개 값 중). 상단 정책 비용과 분리한 참고 실험입니다.
        </p>
      </section>
    </>
  );
}
