import { days, evaluation, seedText } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { DataTable } from '../../../shared/tables';
import {
  BASE,
  BASELINE_RUN,
  CANDIDATE_RUN,
  LIGHTGBM,
  LIGHTGBM_BEFORE,
  TEST,
  TEST_DAYS,
  blockedText,
  precisionText,
  recallText,
} from './evidenceData';

/** ① 기존 v1, ② 기존 설정 재학습, ③ 재학습 + 튜닝 / The three experiments and their training data */
const EXPERIMENTS = [BASE, LIGHTGBM_BEFORE, LIGHTGBM];
const TRAINING = [BASELINE_RUN, CANDIDATE_RUN, CANDIDATE_RUN];
const MEASURES = [
  { label: '테스트 AP', values: EXPERIMENTS.map(r => r.ap), format: (v: number) => v.toFixed(3) },
  { label: '재현율', values: EXPERIMENTS.map(r => r.recall), format: (v: number) => v.toFixed(1) + '%' },
  { label: '정밀도', values: EXPERIMENTS.map(r => r.precision), format: (v: number) => v.toFixed(1) + '%' },
  { label: '정상 차단', values: EXPERIMENTS.map(r => r.blocked), format: (v: number) => count(v) + '건', lower: true },
];

/** 학습 데이터 확대와 튜닝의 효과를 나눠서 보여 준다 / Separates the effect of more data from tuning */
export function LightTrainingComparison() {
  return (
    <section className="o-card ev-training">
      <div className="ev-heading">
        <h2>LightGBM · 학습 데이터 확대와 튜닝 전후 비교</h2>
        <span>
          동일 평가 거래 {count(TEST.total)}건 · {TEST_DAYS}일차(거래일)
        </span>
      </div>
      <p>
        기존 설정으로 {BASELINE_RUN.trainDays[1] + 1}~{CANDIDATE_RUN.trainDays[1]}일차(거래일) 거래{' '}
        {count(CANDIDATE_RUN.trainRows - BASELINE_RUN.trainRows)}건을 더 학습한 뒤, 같은 학습 데이터에서 설정을 조정한
        결과를 비교했습니다.
      </p>
      <DataTable
        label="LightGBM 세 가지 실험 비교"
        columns={['비교 항목', '① 기존 v1', '② 기존 설정 재학습', '③ 재학습 + 튜닝']}
      >
        {[
          ['학습 구간', (run: typeof BASELINE_RUN) => days(run.trainDays) + '일'] as const,
          ['학습 거래', (run: typeof BASELINE_RUN) => count(run.trainRows) + '건'] as const,
        ].map(([label, text]) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            {TRAINING.map((run, i) => (
              <td key={i}>{text(run)}</td>
            ))}
          </tr>
        ))}
        {MEASURES.map(({ label, values, format, lower }) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            {values.map((v, i) => (
              <td key={i} className={v === (lower ? Math.min(...values) : Math.max(...values)) ? 'ev-best' : ''}>
                <span className="ev-measure">
                  <i aria-hidden style={{ width: (100 * v) / Math.max(...values) + '%' }} />
                  {format(v)}
                </span>
              </td>
            ))}
          </tr>
        ))}
      </DataTable>
      <div className="o-grid2 ev-steps">
        <div>
          <b>① → ②　학습 거래 {(100 * (CANDIDATE_RUN.trainRows / BASELINE_RUN.trainRows - 1)).toFixed(1)}% 증가</b>
          <p>
            {recallText(BASE, LIGHTGBM_BEFORE)} {blockedText(BASE, LIGHTGBM_BEFORE)}
          </p>
        </div>
        <div>
          <b>② → ③　같은 데이터로 튜닝</b>
          <p>
            {blockedText(LIGHTGBM_BEFORE, LIGHTGBM)} {precisionText(LIGHTGBM_BEFORE, LIGHTGBM)}{' '}
            {recallText(LIGHTGBM_BEFORE, LIGHTGBM)}
          </p>
        </div>
      </div>
      <p>
        재현율·정밀도·정상 차단은 81점 기준입니다. AP(Average Precision, 평균 정밀도)는 기준 점수를 하나로 정하지 않고,
        기준을 높은 점수부터 낮은 점수까지 바꿔 가며 잡은 사기 비율과 그때의 정밀도를 함께 반영한 값입니다. 즉 여러
        임계값을 종합합니다. 진한 테두리 칸은 각 줄의 ①②③ 중 가장 좋은 값입니다.
      </p>
      <p>
        이 비교({evaluation.label}) 기준: ①은 기존 모델 한 개, ②와 ③은 시드 {seedText()}의 평균입니다. ①과 ②는 학습
        시기와 표본 구성도 달라 건수 증가만의 효과로 해석하기 어렵습니다.
      </p>
    </section>
  );
}
