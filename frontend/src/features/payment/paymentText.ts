/** 결제 화면에서 쓰는 상태와 사유 문구 / Status and reason wording on the payment screen */
export const STATUS: Record<string, string> = {
  PROCEED: '정상 진행',
  AUTH_REQUIRED: '추가 본인 확인 필요',
  AUTH_RETRY_AVAILABLE: '인증 시간 만료 · 재발송 가능',
  BLOCKED: '차단',
  HELD: '보류',
};
export const REASON: Record<string, string> = {
  LOW_RISK: '낮은 위험',
  RISK_SIGNAL: '위험 신호 (진행)',
  PASS_REQUIRED: '추가 인증 필요 (71~80점)',
  HIGH_RISK: '고위험 즉시 차단 (81점 이상)',
  PASS_VERIFIED: '추가 인증 성공',
  PASS_FAILED: '추가 인증 실패',
  PASS_UNAVAILABLE: '인증 불가로 보류',
  PASS_EXPIRED: '인증 시간 만료',
  EMAIL_OTP_REQUIRED: '이메일 인증번호 확인 필요 (71~80점)',
  EMAIL_OTP_VERIFIED: '이메일 인증 성공',
  EMAIL_OTP_FAILED: '인증번호 5회 틀림',
  EMAIL_OTP_EXPIRED: '인증 시간 만료',
  EMAIL_OTP_RETRY: '인증번호 다시 보냄',
};
