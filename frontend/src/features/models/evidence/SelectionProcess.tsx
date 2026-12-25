import { days, seedText } from '../../../data/backtestResults';
import { count } from '../../../shared/format';
import { BASELINE_RUN, CANDIDATE_RUN, SELECTION_DAYS, TEST, TEST_DAYS } from './evidenceData';

/** [단계, 확인된 결과와 남은 검증] / Step and what is confirmed or still open */
const STEPS = [
  [
    '문제 정의',
    `사기 ${count(TEST.fraud)}건 / ${count(TEST.total)}건. 정상만 예측해도 정확도 ${(100 * (1 - TEST.fraud / TEST.total)).toFixed(1)}%라 사기 탐지 성과를 함께 봅니다.`,
  ],
  ['지표와 비용', '선택 구간 AP로 튜닝합니다. 비용 단가는 미합의이며 사전 확정 기록이 없습니다.'],
  ['자원과 시간', '동일 탐색 횟수만 확인했습니다. 장비 예산과 학습 시간 비교 자료는 없습니다.'],
  ['후보 구성', '트리, 신경망, 선형 모델 등 기준 모델 포함 11개 구성을 비교했습니다.'],
  [
    '비교 조건',
    `후보는 ${days(CANDIDATE_RUN.trainDays)}일차(거래일) 학습, ${SELECTION_DAYS}일차(거래일) 선택입니다. 기존 v1은 ${days(BASELINE_RUN.trainDays)}일에 학습했고 테스트만 동일합니다.`,
  ],
  ['후보 압축', '튜닝 대상은 LightGBM과 XGBoost입니다. 전체 순위에서 자동 선발했다는 기록은 없습니다.'],
  ['튜닝', '각 8개 설정을 선택 구간 AP로 비교했습니다.'],
  ['안정성', `두 튜닝 후보의 시드 ${seedText()} 결과입니다. 여러 독립 테스트 기간 검증은 미확인입니다.`],
  ['운영 비용과 속도', '임계값과 예상 비용을 비교했습니다. 동일 부하 추론 p95·CPU·메모리는 미확인입니다.'],
  [
    '최종 테스트',
    `${TEST_DAYS}일차(거래일)을 후보 학습에서 제외했습니다. 이미 살펴본 기간이라 새 기간 독립 검증이 남았습니다.`,
  ],
  ['후보 선정', '선택 구간 AP 기준 LightGBM 우선, XGBoost 차순위입니다.'],
  [
    '등록과 운영',
    '보고서에 MLflow fraud-model v1 등록 기록이 있습니다. 후보 배포와 실제 API 버전 일치는 미확인입니다.',
  ],
];

export function SelectionProcess() {
  return (
    <details className="o-card impact-process">
      <summary>모델 선정 12단계 · 확인된 결과와 남은 검증</summary>
      <ol>
        {STEPS.map(([title, detail]) => (
          <li key={title}>
            <b>{title}</b>　{detail}
          </li>
        ))}
      </ol>
    </details>
  );
}
