import { days, evaluation, type Evidence } from '../../data/backtestResults';
import { count } from '../../shared/format';

const [baseline, lightgbm, xgboost] = evaluation.evidence;

/** 운영 모델을 대신할 후보. algorithm은 재학습 결과의 이름과 같다 / Candidates; `algorithm` matches retraining results */
export const CANDIDATES = [
  { name: 'LightGBM 튜닝', algorithm: 'lightgbm', evidence: lightgbm },
  { name: 'XGBoost 튜닝', algorithm: 'xgboost', evidence: xgboost },
];
export type Candidate = (typeof CANDIDATES)[number];

/** 비교표 한 줄. 시드 평균이며 값은 backtestResults.ts의 evaluation / One comparison row, seed averages */
type MetricRow = {
  label: string;
  /** 표 아래 문장에 쓰는 짧은 이름 / Short name used in the sentence below the table */
  short: string;
  read: (evidence: Evidence) => number;
  format: (value: number) => string;
  lowerIsBetter?: boolean;
};
const ap = (value: number) => value.toFixed(3);
const cases = (value: number) => count(value) + '건';
const percentText = (value: number) => value.toFixed(1) + '%';
export const ROWS: MetricRow[] = [
  {
    label: `선택 구간 AP (${days(evaluation.selectionDays)}일차(거래일) · 후보 선정 기준)`,
    short: 'AP',
    read: e => e.selectionAp ?? NaN,
    format: ap,
  },
  { label: `테스트 AP (${days(evaluation.test.days)}일차(거래일))`, short: 'AP', read: e => e.ap, format: ap },
  {
    label: '그냥 통과한 사기 (71점 미만)',
    short: '놓친 사기 건수',
    read: e => e.missed,
    format: cases,
    lowerIsBetter: true,
  },
  {
    label: '그냥 통과한 사기 금액',
    short: '놓친 사기 금액',
    read: e => e.amount,
    format: value => '$' + count(value),
    lowerIsBetter: true,
  },
  {
    label: '막힌 정상 결제 (81점 이상)',
    short: '정상 차단',
    read: e => e.blocked,
    format: cases,
    lowerIsBetter: true,
  },
  {
    label: '본인 확인 요청 (71~80점)',
    short: '추가 인증',
    read: e => e.challenges,
    format: cases,
    lowerIsBetter: true,
  },
  { label: '81점 이상 재현율', short: '재현율', read: e => e.recall, format: percentText },
  { label: '81점 이상 정밀도', short: '정밀도', read: e => e.precision, format: percentText },
];

export const baselineValue = (row: MetricRow) => row.read(baseline);

/** 두 후보 중 나은 쪽. 값이 없거나 같으면 없음 / The better candidate, if any */
export function winner({ read, lowerIsBetter }: MetricRow): Candidate | undefined {
  const [a, b] = CANDIDATES;
  const [x, y] = [read(a.evidence), read(b.evidence)];
  if (Number.isNaN(x) || Number.isNaN(y) || x === y) return undefined;
  return (lowerIsBetter ? x < y : x > y) ? a : b;
}
/** 후보가 앞선 지표 이름. 표 아래 문장이 숫자와 함께 바뀐다 / Metrics a candidate wins, for the sentence below the table */
export const winsOf = (candidate: Candidate) =>
  [...new Set(ROWS.filter(row => winner(row) === candidate).map(row => row.short))].join('·') || '없음';
