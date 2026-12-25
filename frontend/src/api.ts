export type Transaction = {
  transaction_id: number;
  risk_score: number | null;
  status: string;
  reason: string;
  model_version: string | null;
  policy_version: string | null;
  authentication: { method: string; status: string; attempt: number; expires_at: string | null } | null;
  review_reasons?: string[];
  review_model_version?: string | null;
  review_detected_at?: string | null;
  label_status?: 'pending' | 'confirmed';
  is_fraud?: boolean | null;
  labeled_at?: string | null;
};
// Alert responses contain the decision snapshot, not model/authentication details.
export type Alert = Pick<Transaction, 'transaction_id' | 'risk_score' | 'status' | 'reason'> & {
  alert_id: number;
  created_at: string;
  read_at: string | null;
};
export type Dashboard = {
  risk_detected_count: number;
  high_risk_blocked_count: number;
  confirmed_fraud_count: number;
  unread_alert_count: number;
};
export type Page<T> = { items: T[]; next_before_id: number | null };
export type User = { username: string; password_change_required?: boolean };
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, {
      ...init,
      signal: init.signal ?? AbortSignal.timeout(15000),
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', ...init.headers },
    });
  } catch {
    throw new ApiError(0, '서버에 연결할 수 없거나 응답 시간이 초과되었습니다. 다시 시도해 주세요.');
  }
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: '세션이 만료되었거나 로그인 정보가 올바르지 않습니다.',
      403: '이 작업을 수행할 권한이 없습니다.',
      404: '요청한 항목 또는 API를 찾을 수 없습니다.',
      409: '요청이 충돌했습니다. 기존 거래를 확인해 주세요.',
      422: '입력값을 확인해 주세요.',
      503: '서비스가 일시적으로 이용 불가합니다.',
    };
    throw new ApiError(
      response.status,
      messages[response.status] || '서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.',
    );
  }
  if (response.status === 204) return undefined as T;
  if (!response.headers.get('content-type')?.includes('application/json'))
    throw new ApiError(502, 'API 응답 형식이 올바르지 않습니다. 백엔드 연동을 확인해 주세요.');
  return response.json();
}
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
export const initialTransactions: Transaction[] = [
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
export const initialAlerts: Alert[] = [{ ...initialTransactions[0], alert_id: 1, created_at: '', read_at: null }];
// 팀 정책(backend/checkout/decision.py choose_action, ml/config.py POLICY_BANDS): 표시 점수 = floor(확률 x 100), 0~100 정수.
// 50 미만 정상 / 51~70 정상+위험 신호 / 71~80 PASS 추가 인증 / 81 이상 차단. 반올림하지 않아 80.9가 81로 보이지 않는다.
export const POLICY_BANDS_LABEL = '0~50 정상 · 51~70 정상+위험 신호 · 71~80 PASS 추가 인증 · 81~100 차단';
export const score = (n: number | null) => (n === null ? '점수 없음' : String(Math.floor(n + 1e-9)));
export const dateTime = (s: string | null) =>
  s
    ? new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium' }).format(
        new Date(s),
      )
    : '—';
export const labels: Record<string, string> = {
  PROCEED: '정상 진행',
  BLOCKED: '차단',
  AUTH_REQUIRED: '추가 인증',
  AUTH_RETRY_AVAILABLE: '재인증 가능',
  HELD: '보류',
  HIGH_RISK: '고위험 즉시 차단 (81점 이상)',
  EMAIL_OTP_REQUIRED: '이메일 인증번호 확인 필요',
  EMAIL_OTP_RETRY: '이메일 인증번호 다시 보냄',
  EMAIL_OTP_VERIFIED: '이메일 인증 성공',
  EMAIL_OTP_FAILED: '인증번호 5회 틀림',
  EMAIL_OTP_EXPIRED: '인증 시간 만료 (다시 받은 번호까지)',
  LOW_RISK: '정상 거래',
  RISK_SIGNAL: '위험 신호 감지',
  STEP_UP_AUTH: '추가 본인 확인 필요',
  MODEL_CURRENCY_UNSUPPORTED: '지원하지 않는 통화',
};

Object.assign(labels, {
  PASS_REQUIRED: '추가 본인 확인 필요',
  PASS_RETRY: '본인 확인 재시도',
  PASS_EXPIRED: '본인 확인 만료',
  PASS_VERIFIED: '본인 확인 완료',
  PASS_FAILED: '본인 확인 실패',
  PASS_UNAVAILABLE: '인증 서비스 이용 불가',
  MODEL_LOAD_FAILED: '모델 불러오기 실패',
  INVALID_MODEL_SCORE: '유효하지 않은 모델 점수',
  PREDICTION_FAILED: '모델 예측 실패',
  MODEL_BUSY: '모델 처리 중',
  MODEL_UNAVAILABLE: '모델 이용 불가',
  PREDICTION_TIMEOUT: '모델 예측 시간 초과',
});
/** 알림 구분: 81점 즉시 차단 / 이메일 인증 실패 / Alert kind by decision reason */
export const alertKind = (reason: string) =>
  reason.startsWith('EMAIL_OTP_') ? { cls: 'otp', text: '이메일 인증 실패' } : { cls: 'high', text: '81점 즉시 차단' };
