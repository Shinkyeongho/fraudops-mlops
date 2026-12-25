import { took } from './paymentApi';
import { STATUS } from './paymentText';
import type { PaymentStep } from './usePaymentFlow';

/** 같은 거래가 거쳐 온 단계 / Steps of one payment */
export function PaymentHistory({ steps }: { steps: PaymentStep[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>단계</th>
            <th>시각</th>
            <th>거래 ID</th>
            <th>점수</th>
            <th>상태</th>
            <th>사유</th>
            <th>인증</th>
            <th>응답 시간</th>
          </tr>
        </thead>
        <tbody>
          {steps.map((step, i) => (
            <tr key={i}>
              <td>{step.label}</td>
              <td>{step.at}</td>
              <td>#{step.result.transaction_id}</td>
              <td>{step.result.risk_score === null ? '없음' : Math.floor(step.result.risk_score)}</td>
              <td>{STATUS[step.result.status] || step.result.status}</td>
              <td>{step.result.reason}</td>
              <td>
                {step.result.authentication
                  ? `${step.result.authentication.method} · ${step.result.authentication.status} · ${step.result.authentication.attempt}회차`
                  : '해당 없음'}
              </td>
              <td>{took(step.result)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
