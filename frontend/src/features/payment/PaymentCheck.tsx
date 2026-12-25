/**
 * 결제 판정 흐름 확인 화면: 금액 입력 → 결제 요청 → 추가 인증 → 최종 결과 / Payment decision flow check
 * - 입력 / Input: 금액(USD). 모의 점수 서버에서는 금액이 곧 점수(75 → 75점), 실제 모델은 입력 전체로 점수 계산
 * - 출력 / Output: 같은 거래 ID의 판정 전후 상태
 * - 응답 시간: 브라우저가 요청을 보낸 뒤 응답 본문을 다 받을 때까지 / Response time from send to full body
 */
import { Send, ShieldAlert, ShieldCheck } from 'lucide-react';
import { EmailCodeStep, MockAuthStep, RetryStep } from './AuthSteps';
import { PaymentHistory } from './PaymentHistory';
import { REASON, STATUS } from './paymentText';
import { took, type PayResult } from './paymentApi';
import { usePaymentFlow, type PaymentFlow } from './usePaymentFlow';

const AMOUNTS = ['30', '60', '75', '81'];

export function PaymentCheck() {
  const flow = usePaymentFlow();
  const { amount, setAmount, busy, error, notice, current, isEmail, submit } = flow;
  const auth = current?.authentication;
  const tag = !current ? 'TEST' : !auth ? 'TEST · 인증 없음' : isEmail ? 'TEST · EMAIL_OTP' : 'TEST · PASS_MOCK';
  return (
    <section className="panel detail">
      <div className="panel-title">
        <div>
          <h2>결제 판정 흐름 확인</h2>
          <p>결제 요청 → 위험 점수 판정 → 진행 · 추가 인증 · 차단</p>
        </div>
        <span className="subtle-tag">{tag}</span>
      </div>
      <div className="actions">
        <label>
          금액 (USD) <input type="number" min={0} value={amount} onChange={e => setAmount(e.target.value)} />
        </label>
        {AMOUNTS.map(v => (
          <button key={v} className="secondary" onClick={() => setAmount(v)}>
            {v}
          </button>
        ))}
        <button className="primary" disabled={busy || amount === ''} onClick={submit}>
          <Send size={14} />
          결제 요청
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {notice && <div className="notice">{notice}</div>}
      {current && <CurrentPayment flow={flow} payment={current} />}
      {flow.history.length > 0 && <PaymentHistory steps={flow.history} />}
    </section>
  );
}

/** 지금 거래의 판정과 다음에 할 일 / Current decision and the next step */
function CurrentPayment({ flow, payment }: { flow: PaymentFlow; payment: PayResult }) {
  const { decided, isEmail } = flow;
  return (
    <div className="card-input">
      <h2>
        {payment.status === 'BLOCKED' ? <ShieldAlert size={18} /> : <ShieldCheck size={18} />} 거래 #
        {payment.transaction_id} · {STATUS[payment.status] || payment.status}
      </h2>
      <p>
        위험 점수 {payment.risk_score === null ? '없음' : Math.floor(payment.risk_score)}점 ·{' '}
        {REASON[payment.reason] || payment.reason}
        {decided && (
          <>
            {' '}
            · 판정 응답 시간 <b>{took(decided)}</b>
          </>
        )}
      </p>
      {payment.status === 'AUTH_REQUIRED' && isEmail && <EmailCodeStep flow={flow} payment={payment} />}
      {payment.status === 'AUTH_RETRY_AVAILABLE' && <RetryStep flow={flow} />}
      {payment.status === 'AUTH_REQUIRED' && !isEmail && <MockAuthStep flow={flow} payment={payment} />}
      {payment.status === 'PROCEED' && payment.authentication && (
        <div className="notice">본인 확인이 끝나 결제가 진행되었습니다.</div>
      )}
      {payment.status === 'BLOCKED' && (
        <div className="error">이 결제는 차단되었습니다. 결제를 진행할 수 없습니다.</div>
      )}
    </div>
  );
}
