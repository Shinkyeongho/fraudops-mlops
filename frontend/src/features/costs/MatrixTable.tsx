import type { ThresholdRow } from '../../data/backtestResults';
import { count, percent } from '../../shared/format';
import { Pairs } from '../../shared/tables';
import { FRAUD, NORMAL, V1, CANDIDATE, matrix, points } from './costs';
import { BASELINE_NAME, CANDIDATE_NAME } from './labels';

/** 같은 기준에서 기존 모델과 후보를 나란히 / Baseline and candidate at the same threshold */
export function MatrixPair({ index }: { index: number }) {
  return (
    <div className="me-mxs">
      <MatrixTable title={BASELINE_NAME} row={V1[index]} />
      <MatrixTable title={CANDIDATE_NAME} row={CANDIDATE[index]} base={V1[index]} />
    </div>
  );
}

/** 혼동행렬 하나. base를 주면 칸마다 차이를 함께 보여 준다 / One confusion matrix, with differences when `base` is given */
function MatrixTable({ title, row, base }: { title: string; row: ThresholdRow; base?: ThresholdRow }) {
  const m = matrix(row),
    b = base && matrix(base);
  return (
    <div className="me-mx">
      <h3>{title}</h3>
      <table aria-label={title + ' 혼동행렬'}>
        <thead>
          <tr>
            <th></th>
            <th>걸림 (≥{points(row.threshold)})</th>
            <th>기준 미만 (&lt;{points(row.threshold)})</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th>실제 사기 {count(FRAUD)}</th>
            <td className="tp">
              <b>{count(m.tp)}</b>
              <small>잡은 사기 TP</small>
              <Change value={m.tp} before={b?.tp} />
            </td>
            <td className="fn">
              <b>{count(m.fn)}</b>
              <small>놓친 사기 · 미탐 FN</small>
              <Change value={m.fn} before={b?.fn} lowerIsBetter />
            </td>
          </tr>
          <tr>
            <th>실제 정상 {count(NORMAL)}</th>
            <td className="fp">
              <b>{count(m.fp)}</b>
              <small>기준 이상 정상 · 오탐 FP</small>
              <Change value={m.fp} before={b?.fp} lowerIsBetter />
            </td>
            <td className="tn">
              <b>{count(m.tn)}</b>
              <small>기준 미만 정상 TN</small>
              <Change value={m.tn} before={b?.tn} />
            </td>
          </tr>
        </tbody>
      </table>
      <Pairs
        className="me-kpi"
        items={[
          ['재현율', percent(m.rec)],
          ['정밀도', percent(m.prec)],
          ['오탐률', percent(m.fpr, 2)],
          ['미탐률', percent(m.fnr)],
          ['정확도', percent(m.acc, 2)],
        ]}
      />
    </div>
  );
}

/** 앞 모델과의 차이. 좋아지면 초록 / Difference from the baseline, green when better */
function Change({ value, before, lowerIsBetter }: { value: number; before?: number; lowerIsBetter?: boolean }) {
  if (before === undefined || value === before) return null;
  const up = value > before;
  return (
    <em className={up === !lowerIsBetter ? 'me-good' : 'me-bad'}>
      {up ? '+' : '−'}
      {count(Math.abs(value - before))}
    </em>
  );
}
