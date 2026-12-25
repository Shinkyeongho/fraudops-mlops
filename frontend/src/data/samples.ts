import type { Alert, Transaction } from '../api/types';

// 샘플 모드 데이터: 실제 API 응답이 아님.
// 출처: 팀 레포 fraudops-mlops ml/serving/examples/expected_scores.json (커밋 9fddb2e).
//   거래 ID = 해당 요청 파일의 IEEE 원본 TransactionID, risk_score = expected_score x 100 (backend/api/responses.py serialize와 같은 환산).
//   status/reason = backend/checkout/decision.py choose_action 규칙, policy_version = backend/main.py POLICY_VERSION.
//   model_version은 이 3건에 대해 확인된 값이 없어 null(버전 미확인)로 둔다.
export const SAMPLE_POLICY_VERSION = 'draft-v1-block-81';
export const sampleSources: Record<number, string> = {
  3343244: 'request_high_risk.json · 신원 정보 있는 사기 거래 (isFraud=1)',
  3350152: 'request_with_identity.json · 신원 정보 있는 정상 거래 (isFraud=0)',
  3418703: 'request_no_identity.json · 신원 정보 없는 정상 거래 (isFraud=0)',
};
export const sampleTransactions: Transaction[] = [
  {
    transaction_id: 3343244,
    risk_score: 0.9997110153040163 * 100,
    status: 'BLOCKED',
    reason: 'HIGH_RISK',
    model_version: null,
    policy_version: SAMPLE_POLICY_VERSION,
    authentication: null,
  },
  {
    transaction_id: 3350152,
    risk_score: 0.0011193219261604415 * 100,
    status: 'PROCEED',
    reason: 'LOW_RISK',
    model_version: null,
    policy_version: SAMPLE_POLICY_VERSION,
    authentication: null,
  },
  {
    transaction_id: 3418703,
    risk_score: 0.0003661218258590588 * 100,
    status: 'PROCEED',
    reason: 'LOW_RISK',
    model_version: null,
    policy_version: SAMPLE_POLICY_VERSION,
    authentication: null,
  },
];
// 알림 생성 시각은 출처가 없으므로 비워 둔다(화면에는 '—').
export const sampleAlerts: Alert[] = [{ ...sampleTransactions[0], alert_id: 1, created_at: '', read_at: null }];
