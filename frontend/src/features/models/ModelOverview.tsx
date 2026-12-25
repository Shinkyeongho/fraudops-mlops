import { useState } from 'react';
import type { Api } from '../../api/client';
import { CardHeader } from '../../shared/headings';
import { Tag } from '../../shared/tags';
import { ConfusionCard } from '../costs/ConfusionCard';
import { LiveComparison } from '../retraining/LiveComparison';
import type { RetrainingRun } from '../retraining/runs';
import { CandidateTable } from './CandidateTable';
import { CurrentModelCard, SampleModelCard } from './CurrentModelCard';
import { ModelCharts } from './ModelCharts';
import { SwitchControls } from './SwitchControls';
import { SwitchHistory } from './SwitchHistory';
import { CANDIDATES } from './candidates';
import type { CurrentModel } from './currentModel';
import { useModelSwitch } from './useModelSwitch';

export type ModelViewProps = {
  username: string;
  api: Api;
  demo: boolean;
  model?: CurrentModel;
  run?: RetrainingRun;
  message: string;
};

/** 운영 현황: 운영 모델, 점수 정책, 후보 비교, 승격·복구 / Current model, score policy, candidates and switching */
export function ModelOverview({ username, api, demo, model, run, message }: ModelViewProps) {
  const [pick, setPick] = useState(CANDIDATES[0]);
  const modelSwitch = useModelSwitch({ api, demo, model });
  return (
    <>
      <div className="o-grid2">
        {demo ? <SampleModelCard /> : <CurrentModelCard model={model} />}
        <ScorePolicyCard />
      </div>
      {run ? (
        <LiveComparison run={run} />
      ) : (
        !demo && <p className="o-note">{message} · 아래는 고정 백테스트 자료입니다.</p>
      )}
      <ModelCharts tag={<Tag kind="example" />} />
      <ConfusionCard />
      <CandidateTable pick={pick} onPick={setPick}>
        <SwitchControls
          modelSwitch={modelSwitch}
          username={username}
          candidate={pick.name}
          pass={passText(pick.algorithm, run)}
        />
      </CandidateTable>
      <SwitchHistory modelSwitch={modelSwitch} />
    </>
  );
}

/** 교체 조건 통과 문구: 재학습 실행 결과가 있으면 그 실행의 검사 결과, 없으면 고정 백테스트 / Gate text from the live run when available */
function passText(algorithm: string, run?: RetrainingRun) {
  const checks = run?.result?.comparison?.candidates?.[algorithm]?.checks;
  if (!checks?.length) return '교체 조건 5가지 통과 (시드 3개 모두 · 고정 백테스트)';
  const passed = checks.filter(check => check.passed).length;
  return `교체 조건 ${checks.length}가지 중 ${passed}가지 통과 (Airflow Run ${run?.dag_run_id})`;
}

const BANDS = [
  ['0~50', '정상 진행', 'ok'],
  ['51~70', '위험 신호 (진행)', 'sig'],
  ['71~80', '추가 본인 확인 (이메일 6자리)', 'auth'],
  ['81~100', '즉시 차단', 'blk'],
];
function ScorePolicyCard() {
  return (
    <section className="o-card">
      <CardHeader title="점수 정책 · 고정 백테스트 기준">
        <Tag kind="example" title="고정 백테스트 기준 · 현재 운영 정책과 다를 수 있음" />
      </CardHeader>
      <ul className="o-bands">
        {BANDS.map(([range, text, className]) => (
          <li key={range} className={className}>
            <b>{range}</b>
            {text}
          </li>
        ))}
      </ul>
      <p className="o-muted">고정 백테스트에 사용한 기준입니다. 현재 운영 정책은 서버 설정을 확인해 주세요.</p>
    </section>
  );
}
