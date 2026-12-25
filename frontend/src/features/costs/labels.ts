import { days, evaluation } from '../../data/backtestResults';

/** 카드마다 반복해 나오는 이름 / Names repeated on every card */
export const TEST_DAYS = days(evaluation.test.days);
export const SEED = evaluation.matrixSeed;
export const BASELINE_NAME = '기존 LightGBM v1';
export const CANDIDATE_NAME = `재학습 후보 LightGBM 튜닝 (시드 ${SEED})`;
