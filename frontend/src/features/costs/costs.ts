/**
 * 성능·비용 계산 / Error and cost arithmetic
 * - 숫자 출처: data/backtestResults.ts의 evaluation (고정 백테스트, v1과 LightGBM 후보 한 시드)
 * - 서버를 부르지 않는다. 백테스트 결과와 사용자가 고른 비용 가정으로만 계산한다.
 */
import { evaluation, type ThresholdRow } from '../../data/backtestResults';
import type { ErrorCase } from '../../data/errorCases';
import { dollars } from '../../shared/format';

export const { fraud: FRAUD, total: TOTAL } = evaluation.test;
export const NORMAL = TOTAL - FRAUD;
export const V1 = evaluation.thresholds.baseline;
export const CANDIDATE = evaluation.thresholds.candidate;
/** 71점부터 추가 인증, 81점부터 차단 / Policy thresholds */
export const AUTH = 0.71;
export const BLOCK = 0.81;
/** 팀 설정: 거래일로부터 120일 뒤에 정답을 안다 (ml/config.py LABEL_MATURITY_DAYS) / Labels mature after 120 days */
export const LABEL_DELAY_DAYS = 120;
export const isPolicy = (threshold: number) => threshold === AUTH || threshold === BLOCK;
export const rowAt = (rows: ThresholdRow[], threshold: number) => rows.find(row => row.threshold === threshold)!;
export const indexOf = (threshold: number) => V1.findIndex(row => row.threshold === threshold);

/** 기준 이상을 탐지로 셌을 때의 혼동행렬 / Confusion matrix when scores at or above the threshold count as caught */
export function matrix(row: ThresholdRow) {
  const fn = row.missed,
    tp = FRAUD - fn,
    fp = row.blocked,
    tn = NORMAL - fp;
  return {
    tp,
    fp,
    fn,
    tn,
    acc: (tp + tn) / TOTAL,
    fpr: fp / NORMAL,
    fnr: fn / FRAUD,
    rec: tp / FRAUD,
    prec: tp / (tp + fp),
  };
}

/** 화면에서 바꿀 수 있는 비용 가정 / Editable cost assumptions */
export type Assumptions = {
  /** 정상 차단 고정비($/건) */
  fee: number;
  /** 차단 금액 비례 비용(%) */
  rate: number;
  /** 정상 차단 평균액 가정($) */
  avg: number;
  /** 미회수 손실률(%) */
  loss: number;
  /** 추가 인증($/회) */
  auth: number;
  /** 인증으로 막은 사기 금액(%) */
  prevent: number;
};
export const defaultCosts: Assumptions = { fee: 50, rate: 0, avg: 0, loss: 100, auth: 1, prevent: 80 };

/** 정상 거래 한 건을 막았을 때의 비용 / Cost of blocking one legitimate payment */
export const blockUnit = (a: Assumptions, amount = a.avg) => a.fee + (amount * a.rate) / 100;

/** 71점 인증 + 81점 차단 정책의 예상 비용 / Expected cost of the 71/81 policy */
export function bill(rows: ThresholdRow[], a: Assumptions) {
  const auth = rowAt(rows, AUTH),
    block = rowAt(rows, BLOCK);
  /** 71~80점: 두 기준의 차이 / Between the two thresholds */
  const challenged = { fraud: block.missed - auth.missed, normal: auth.blocked - block.blocked };
  const requests = challenged.normal + challenged.fraud;
  const exposed = block.missedAmount - auth.missedAmount;
  const missed = (auth.missedAmount * a.loss) / 100;
  const blocked = block.blocked * blockUnit(a);
  const challenge = requests * a.auth;
  const residual = (((exposed * (100 - a.prevent)) / 100) * a.loss) / 100;
  return {
    requests,
    exposed,
    exposedCount: challenged.fraud,
    missed,
    blocked,
    challenge,
    residual,
    total: missed + blocked + challenge + residual,
  };
}

/** 추가 인증 없이 한 기준으로 바로 막을 때의 비용 / Cost of a single blocking threshold */
export const singleCost = (row: ThresholdRow, a: Assumptions) =>
  (row.missedAmount * a.loss) / 100 + row.blocked * blockUnit(a);

export const points = (threshold: number) => Math.round(threshold * 1000) / 10 + '점';
export const saving = (value: number) =>
  dollars(Math.abs(value)) + (value > 0 ? ' 절감' : value < 0 ? ' 증가' : ' 차이 없음');

/** 점수를 정책의 판정과 색 이름으로 / Score to decision text and class */
export const decide = (s: number) =>
  s >= 81
    ? ['차단', 'blk']
    : s >= 71
      ? ['추가 인증', 'auth']
      : s >= 51
        ? ['위험 신호 후 진행', 'sig']
        : ['정상 진행', 'ok'];

export const isFraud = (item: ErrorCase) => item.kind !== '오탐';
/** 거래 한 건에서 이 점수가 만드는 비용 / Cost of one transaction at this score */
export const caseCost = (item: ErrorCase, score: number, a: Assumptions) =>
  isFraud(item) ? (score < 71 ? (item.amt * a.loss) / 100 : 0) : score >= 81 ? blockUnit(a, item.amt) : 0;
