/**
 * 모델 평가 결과를 모아 두는 한 곳 / Single source for model evaluation results
 * - 모델 관리·선정 근거·성능 비용 분석 화면은 숫자를 직접 쓰지 않고 여기 값만 읽는다.
 * - 지금 값: 팀 main 3b23127 docs/evaluation 고정 백테스트 (02-retrain-model-evidence.md,
 *   02-retrain-seed-results.md, seo-data-model.md §3-3-1·§3-4). 반올림한 요약값이다.
 * - 재학습 결과 API(GET /admin/retraining/requests/{key})는 아직 상태·추천 후보 이름만 준다.
 *   비교 지표가 추가되면 이 파일의 evaluation을 API 응답으로 바꾸면 된다.
 * Each checks row follows approve() order for the seeds below, or one run.
 */
export type Evidence = {
  name: string;
  ap: number;
  selectionAp?: number;
  missed: number;
  amount: number;
  blocked: number;
  challenges: number;
  recall: number;
  precision: number;
  checks: boolean[][];
};

export const evidence: Evidence[] = [
  {
    name: 'LightGBM v1',
    ap: 0.529,
    missed: 1334,
    amount: 261764,
    blocked: 170,
    challenges: 147,
    recall: 36.9,
    precision: 82.7,
    checks: [],
  },
  {
    name: 'LightGBM 튜닝',
    ap: 0.607,
    selectionAp: 0.686,
    missed: 1210,
    amount: 249033,
    blocked: 136,
    challenges: 117,
    recall: 42.4,
    precision: 87.3,
    checks: [
      [true, true, true, true, true],
      [true, true, true, true, true],
      [true, true, true, true, true],
    ],
  },
  {
    name: 'XGBoost 튜닝',
    ap: 0.595,
    selectionAp: 0.675,
    missed: 1203,
    amount: 249322,
    blocked: 152,
    challenges: 144,
    recall: 42.6,
    precision: 86.1,
    checks: [
      [true, true, true, true, true],
      [true, true, true, true, true],
      [true, true, true, true, true],
    ],
  },
  {
    name: 'LightGBM 재학습 (v1 설정)',
    ap: 0.588,
    missed: 1142,
    amount: 239794,
    blocked: 199,
    challenges: 257,
    recall: 44,
    precision: 83,
    checks: [
      [true, true, true, true, true],
      [true, true, true, true, true],
      [true, true, true, true, true],
    ],
  },
  {
    name: 'LightGBM + 최근가중치',
    ap: 0.589,
    missed: 1158,
    amount: 243520,
    blocked: 188,
    challenges: 228,
    recall: 43.5,
    precision: 83.7,
    checks: [
      [true, true, true, true, true],
      [true, true, true, true, true],
      [true, true, true, true, true],
    ],
  },
  {
    name: 'XGBoost (튜닝 전)',
    ap: 0.566,
    missed: 1132,
    amount: 239038,
    blocked: 262,
    challenges: 343,
    recall: 43.9,
    precision: 78.8,
    checks: [
      [true, true, true, false, true],
      [true, true, true, false, true],
      [true, true, true, false, true],
    ],
  },
  {
    name: 'PyTorch MLP (Gold 470)',
    ap: 0.515,
    missed: 865,
    amount: 157781,
    blocked: 1516,
    challenges: 1233,
    recall: 53,
    precision: 43.8,
    checks: [
      [false, true, true, false, false],
      [false, true, true, false, false],
      [false, true, true, false, false],
    ],
  },
  {
    name: '랜덤포레스트 (mlcamp)',
    ap: 0.509,
    missed: 1399,
    amount: 280666,
    blocked: 136,
    challenges: 298,
    recall: 30.4,
    precision: 83.2,
    checks: [[false, false, false, true, true]],
  },
  {
    name: '결정나무 (mlcamp)',
    ap: 0.357,
    missed: 888,
    amount: 155319,
    blocked: 3296,
    challenges: 2344,
    recall: 50.1,
    precision: 25.1,
    checks: [[false, true, true, false, false]],
  },
  {
    name: '로지스틱 회귀 (mlcamp)',
    ap: 0.166,
    missed: 1046,
    amount: 192354,
    blocked: 2976,
    challenges: 1612,
    recall: 43.1,
    precision: 24.3,
    checks: [[false, true, true, false, false]],
  },
  {
    name: '원천 6피처',
    ap: 0.254,
    missed: 2128,
    amount: 337370,
    blocked: 3,
    challenges: 23,
    recall: 2.8,
    precision: 95.4,
    checks: [[false, false, false, true, false]],
  },
];

/** 임계값 이상 = 걸림(본인 확인 또는 차단). [임계값, 재현율, 정밀도, 놓친 사기, 놓친 금액, 걸린 정상] */
/** 점수 기준 하나의 결과. missed와 missedAmount는 기준 미만 사기, blocked는 기준 이상 정상 / Result at one threshold */
export type ThresholdRow = {
  threshold: number;
  recall: number;
  precision: number;
  missed: number;
  missedAmount: number;
  blocked: number;
};
const thresholdRows = (rows: [number, number, number, number, number, number][]): ThresholdRow[] =>
  rows.map(([threshold, recall, precision, missed, missedAmount, blocked]) => ({
    threshold,
    recall,
    precision,
    missed,
    missedAmount,
    blocked,
  }));

type Run = { name: string; trainDays: [number, number]; trainRows: number };

export const evaluation = {
  /** 화면에 붙는 출처 표시 */
  label: '12/16 고정 백테스트',
  source: { commit: '3b23127', url: 'https://github.com/GitJANG961013/fraudops-mlops/blob/3b23127/docs/evaluation/' },
  /** 같은 평가 거래 (테스트 구간) */
  test: { days: [162, 182] as [number, number], total: 58731, fraud: 2209 },
  /** 후보 설정을 고른 구간 */
  selectionDays: [146, 161] as [number, number],
  /** 후보는 이 시드들로 반복 학습해 평균을 낸다 */
  seeds: [42, 11, 101],
  /** 혼동행렬·임계값별 표는 이 시드 한 번의 결과 */
  matrixSeed: 42,
  baseline: { name: 'LightGBM v1', trainDays: [1, 101], trainRows: 356216 } as Run,
  candidate: { name: 'LightGBM 튜닝', trainDays: [1, 145], trainRows: 484847 } as Run,
  thresholds: {
    baseline: thresholdRows([
      [0.1, 66.3, 22.9, 745, 169269, 4923],
      [0.185, 58.2, 34.9, 924, 204099, 2401],
      [0.3, 52.0, 48.2, 1061, 231167, 1235],
      [0.4, 48.5, 58.2, 1137, 242005, 769],
      [0.5, 45.9, 65.2, 1194, 249694, 542],
      [0.6, 43.2, 71.4, 1255, 255645, 382],
      [0.71, 39.6, 77.3, 1334, 261764.3125, 257],
      [0.81, 36.9, 82.7, 1394, 268603.6875, 170],
      [0.9, 31.3, 86.8, 1518, 280297, 105],
    ]),
    candidate: thresholdRows([
      [0.1, 66.7, 38.3, 735, 156887, 2378],
      [0.185, 59.6, 50.2, 892, 191780, 1307],
      [0.3, 55.0, 62.9, 994, 214997, 717],
      [0.4, 52.3, 69.9, 1054, 228983, 497],
      [0.5, 50.4, 75.4, 1096, 233872, 363],
      [0.6, 48.5, 79.8, 1138, 238229, 271],
      [0.71, 45.3, 84.2, 1209, 249181, 188],
      [0.81, 41.9, 87.2, 1283, 255915.671875, 136],
      [0.9, 38.0, 90.2, 1369, 264436, 91],
    ]),
  },
  evidence,
};

export const days = ([a, b]: [number, number]) => `${a}~${b}`;
export const seedText = (seeds = evaluation.seeds) => seeds.join('·');

/**
 * 감시 고정 백테스트 (신경호 487d1e4) / Fixed monitoring backtest
 * - 출처: docs/evaluation/kyeongho-challenger-monitoring/drift-backtest.json · README.md
 * - 기준 구간 102~130일차 88,957건. 같은 v1 점수·거래 금액의 7일 단위 PSI.
 * - 재현율은 162~182일차만 (IEEE-CIS 역사 라벨). 운영 DB 결과가 아니다. 경보 임계값 미설정.
 * Source: drift-backtest.json (historical fixed backtest only, not live DB).
 */
export type DriftWindow = {
  days: [number, number];
  rows: number;
  amountPsi: number | null;
  scorePsi: number | null;
  fraud?: number;
  recall71?: number;
  recall81?: number;
};
export const driftBacktest = {
  baselineDays: [102, 130] as [number, number],
  baselineRows: 88957,
  alertThreshold: null as number | null,
  minimumRows: 1000,
  windows: [
    { days: [131, 137], rows: 18589, amountPsi: 0.0028, scorePsi: 0.00313 },
    { days: [138, 144], rows: 18417, amountPsi: 0.00076, scorePsi: 0.00553 },
    { days: [145, 151], rows: 19035, amountPsi: 0.00114, scorePsi: 0.00222 },
    { days: [152, 158], rows: 22018, amountPsi: 0.00247, scorePsi: 0.00552 },
    { days: [159, 161], rows: 8577, amountPsi: null, scorePsi: null },
    {
      days: [162, 168],
      rows: 21038,
      amountPsi: 0.00738,
      scorePsi: 0.00275,
      fraud: 729,
      recall71: 36.8,
      recall81: 34.4,
    },
    {
      days: [169, 175],
      rows: 19941,
      amountPsi: 0.00646,
      scorePsi: 0.01179,
      fraud: 733,
      recall71: 41.2,
      recall81: 39.2,
    },
    {
      days: [176, 182],
      rows: 17752,
      amountPsi: 0.00215,
      scorePsi: 0.00392,
      fraud: 747,
      recall71: 40.8,
      recall81: 37.1,
    },
  ] as DriftWindow[],
};
