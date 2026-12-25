import { Mail, RotateCw } from 'lucide-react';
import type { PayResult } from './paymentApi';
import type { PaymentFlow } from './usePaymentFlow';

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

/** 이메일 인증번호 보내기와 확인 / Send and verify the email code */
export function EmailCodeStep({ flow, payment }: { flow: PaymentFlow; payment: PayResult }) {
  const { sent, busy, left, code, setCode, sendCode, verifyCode } = flow;
  return (
    <>
      <div className="notice">
        등록된 메일 {payment.authentication?.email_hint || ''}로 6자리 인증번호를 보냅니다. 맞게 입력하면 같은 거래 #
        {payment.transaction_id}로 결제가 이어집니다. 남은 시간 <b>{mmss(left)}</b>
      </div>
      {!sent ? (
        <div className="actions">
          <button className="primary" disabled={busy || left === 0} onClick={() => sendCode(false)}>
            <Mail size={14} />
            인증번호 보내기
          </button>
        </div>
      ) : (
        <div className="actions">
          <label>
            인증번호{' '}
            <input
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={6}
              placeholder="6자리"
              value={code}
              onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
            />
          </label>
          <button className="primary" disabled={busy || code.length !== 6 || left === 0} onClick={verifyCode}>
            확인
          </button>
        </div>
      )}
    </>
  );
}

/** 시간이 지난 인증번호를 한 번 더 받는다 / One resend after expiry */
export function RetryStep({ flow: { busy, sendCode } }: { flow: PaymentFlow }) {
  return (
    <>
      <div className="notice">인증 시간이 지났습니다. 인증번호를 한 번 더 받을 수 있습니다.</div>
      <div className="actions">
        <button className="primary" disabled={busy} onClick={() => sendCode(true)}>
          <RotateCw size={14} />
          인증번호 다시 보내기
        </button>
      </div>
    </>
  );
}

/** 화면 검증용 모의 인증 / Mock authentication for UI checks */
export function MockAuthStep({ flow: { busy, mock }, payment }: { flow: PaymentFlow; payment: PayResult }) {
  return (
    <>
      <div className="notice">
        추가 본인 확인이 필요합니다. 인증을 마치면 같은 거래 #{payment.transaction_id}로 결제가 이어집니다.
      </div>
      <div className="actions">
        <button className="primary" disabled={busy} onClick={() => mock('verified')}>
          인증 성공 (모의)
        </button>
        <button className="secondary" disabled={busy} onClick={() => mock('failed')}>
          인증 실패 (모의)
        </button>
        <button className="secondary" disabled={busy} onClick={() => mock('unavailable')}>
          인증 불가 (모의)
        </button>
      </div>
    </>
  );
}
