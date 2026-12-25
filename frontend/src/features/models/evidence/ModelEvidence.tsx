import { useState } from 'react';
import { evaluation, type Evidence } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { LightTrainingComparison } from './LightTrainingComparison';
import { ModelRanking } from './ModelRanking';
import { PartialCosts } from './PartialCosts';
import { SelectionProcess } from './SelectionProcess';
import { SelectionReason } from './SelectionReason';
import { LIGHTGBM, LIGHTGBM_BEFORE, XGBOOST, XGBOOST_BEFORE } from './evidenceData';

/** 선정 근거: 왜 이 후보인지 고정 백테스트로 설명 / Why these candidates, from the fixed backtest */
export function ModelEvidence() {
  const [selected, select] = useState(LIGHTGBM);
  return (
    <div className="ev">
      <LightTrainingComparison />
      <SelectionReason />
      <SelectionProcess />
      <div className="o-grid2">
        <Tuning before={LIGHTGBM_BEFORE} after={LIGHTGBM} />
        <Tuning before={XGBOOST_BEFORE} after={XGBOOST} />
      </div>
      <ModelRanking selected={selected} onSelect={select} />
      <PartialCosts selected={selected} />
      <RemainingChecks />
    </div>
  );
}

const signed = (value: number) => (value > 0 ? '+' : '') + count(value);
function Tuning({ before, after }: { before: Evidence; after: Evidence }) {
  return (
    <section className="o-card">
      <h3>
        {after.name} 전후 <small>테스트 AP</small>
      </h3>
      <div className="ev-change">
        {before.ap.toFixed(3)} → <strong>{after.ap.toFixed(3)}</strong>
        <span>+{(after.ap - before.ap).toFixed(3)}</span>
      </div>
      <p>
        정상 차단 {signed(after.blocked - before.blocked)}건 · 통과한 사기 {signed(after.missed - before.missed)}건
      </p>
    </section>
  );
}

function RemainingChecks() {
  const source = evaluation.source.url;
  return (
    <section className="o-card">
      <h2>운영 전 확인 사항</h2>
      <p>
        모델별 추론 p95 · CPU 사용률 · 최대 메모리 사용량은 비교 자료에 실측값이 없습니다. 동일 장비와 입력 부하에서
        측정이 필요합니다.
      </p>
      <p>
        두 모델은 각각 8개 설정을 비교했습니다. 실험 중 이미 확인한 테스트 기간을 다시 사용했으므로 운영 승격 전 새 확정
        거래로 재검증이 필요합니다.
      </p>
      <a href={source + '02-retrain-model-evidence.md'} target="_blank" rel="noreferrer">
        모델 선정 보고서 ↗
      </a>
      <a href={source + '02-retrain-seed-results.md'} target="_blank" rel="noreferrer">
        시드별 승인 기록 ↗
      </a>
    </section>
  );
}
