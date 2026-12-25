import { days, evaluation, type Evidence } from '../../../data/backtestResults';
import { count } from '../../../shared/format';

/** 선정 근거 카드가 함께 쓰는 실험과 표현 / Experiments and wording shared by the evidence cards */
export const { test: TEST, baseline: BASELINE_RUN, candidate: CANDIDATE_RUN } = evaluation;
export const [BASE, LIGHTGBM, XGBOOST, LIGHTGBM_BEFORE, , XGBOOST_BEFORE] = evaluation.evidence;
export const TEST_DAYS = days(TEST.days);
export const SELECTION_DAYS = days(evaluation.selectionDays);
/** 반올림하지 않은 달러 금액 / Dollar amount without rounding */
export const money = (value: number) => '$' + count(value);

const pointGap = (value: number) => Math.abs(value).toFixed(1) + '%p';
/** 두 실험 차이를 문장으로: 숫자가 바뀌면 문장도 같이 바뀐다 / Sentences that follow the numbers */
export const recallText = (a: Evidence, b: Evidence) =>
  `사기 재현율은 ${pointGap(b.recall - a.recall)} ${b.recall >= a.recall ? '올랐' : '낮아졌'}습니다.`;
export const precisionText = (a: Evidence, b: Evidence) =>
  `정밀도는 ${pointGap(b.precision - a.precision)} ${b.precision >= a.precision ? '올랐' : '낮아졌'}습니다.`;
export const blockedText = (a: Evidence, b: Evidence) =>
  `정상 차단은 ${count(Math.abs(b.blocked - a.blocked))}건 ${b.blocked >= a.blocked ? '늘었' : '줄었'}습니다.`;
