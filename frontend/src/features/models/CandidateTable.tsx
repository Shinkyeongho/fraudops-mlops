import type { ReactNode } from 'react';
import { days, evaluation } from '../../data/backtestResults';
import { count } from '../../shared/format';
import { CardHeader } from '../../shared/headings';
import { Source, Tag } from '../../shared/tags';
import { CANDIDATES, ROWS, baselineValue, winner, winsOf, type Candidate } from './candidates';

const [lightgbm, xgboost] = CANDIDATES;
const EVALUATED = count(evaluation.test.total);

/** 후보 모델 비교표. children에는 승격·복구 버튼을 넣는다 / Candidate table; `children` holds the switch controls */
export function CandidateTable({
  pick,
  onPick,
  children,
}: {
  pick: Candidate;
  onPick: (candidate: Candidate) => void;
  children: ReactNode;
}) {
  return (
    <section className="o-card">
      <CardHeader title={`후보 모델 비교 · 같은 거래 ${days(evaluation.test.days)}일차(거래일) ${EVALUATED}건`}>
        <Tag kind="example" />
      </CardHeader>
      <div className="o-table">
        <table className="o-cmp">
          <thead>
            <tr>
              <th>항목</th>
              <th>v1 (현재)</th>
              {CANDIDATES.map(candidate => (
                <th key={candidate.name} className={pick === candidate ? 'on' : ''}>
                  <label>
                    <input type="radio" name="cand" checked={pick === candidate} onChange={() => onPick(candidate)} />
                    {candidate.name}
                  </label>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ROWS.map(row => {
              const before = baselineValue(row);
              const best = winner(row);
              return (
                <tr key={row.label}>
                  <td>{row.label}</td>
                  <td>{Number.isNaN(before) ? '—' : row.format(before)}</td>
                  {CANDIDATES.map(candidate => (
                    <td
                      key={candidate.name}
                      className={(pick === candidate ? 'on ' : '') + (best === candidate ? 'o-win' : '')}
                    >
                      {row.format(row.read(candidate.evidence))}
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="o-muted">
        굵은 초록 = 두 후보 중 나은 쪽. LightGBM은 {winsOf(lightgbm)}에서, XGBoost는 {winsOf(xgboost)}에서 조금
        앞섭니다. 팀은 선택 구간 AP({lightgbm.evidence.selectionAp?.toFixed(3)} &gt;{' '}
        {xgboost.evidence.selectionAp?.toFixed(3)})로 LightGBM을 1순위로 정했습니다. 추론 속도·메모리는 아직 측정
        전입니다.
      </p>
      <div className="o-diff">
        <b>확인 중 · 결과가 서로 다름</b>
        <p>
          12/16 Airflow 재학습 검증(같은 평가 거래 {EVALUATED}건, 로컬 실행·깃 반영 전)에서는 LightGBM은 교체 조건 5개를
          통과했고, <b>XGBoost는 71점·81점 재현율 조건에 미달</b>했습니다. 위 표(커밋된 백테스트 문서)에서는 둘 다
          통과라서, ML 쪽 확인이 끝나면 이 표를 맞춥니다. 적용 검토 대상은 양쪽 모두 LightGBM입니다.
        </p>
      </div>
      {children}
      <Source>docs/evaluation/02-retrain-model-evidence.md · 02-retrain-seed-results.md (시드 3개 평균)</Source>
    </section>
  );
}
