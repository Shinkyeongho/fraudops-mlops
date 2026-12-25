import { MailX, ShieldAlert } from 'lucide-react';
import { alertKind } from '../../shared/decision';

/** 이메일 인증 실패와 고위험 차단을 그림으로 구분 / Tells an email failure from a high-risk block */
export function AlertIcon({ reason, size }: { reason: string; size: number }) {
  return alertKind(reason).cls === 'otp' ? <MailX size={size} /> : <ShieldAlert size={size} />;
}
