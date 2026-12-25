/**
 * 결제 판정 흐름의 상태와 요청 / State and requests of the payment decision flow
 * - 추가 인증 방식은 서버 응답(authentication.method)을 따름 / Auth method follows the server response
 *   · EMAIL_OTP: 인증번호 보내기 → 6자리 입력·남은 시간 → 만료 시 한 번 재발송 → 결과 (docs/email-checkout.md)
 *   · PASS_MOCK: 모의 인증 성공·실패·불가 버튼 (화면 검증용)
 * - 결과를 못 받은 결제는 같은 Idempotency-Key로 다시 보내 한 건으로 처리 / Unconfirmed payments are retried with the same key
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { PayError, pay, type PayResult } from './paymentApi';
import { clearPending, lastTransaction, pendingKey } from './pendingPayment';

const REQUESTED = '결제 요청';
const MOCK_RESULTS = { verified: '인증 성공', failed: '인증 실패', unavailable: '인증 불가' };
type MockResult = keyof typeof MOCK_RESULTS;
export type PaymentStep = { label: string; at: string; result: PayResult };

/** 남은 초 계산 / Seconds left until expires_at */
const secondsLeft = (at?: string | null) => (at ? Math.max(0, Math.ceil((Date.parse(at) - Date.now()) / 1000)) : 0);

export function usePaymentFlow() {
  const [amount, setAmount] = useState('75'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState('');
  const [history, setHistory] = useState<PaymentStep[]>([]);
  const [code, setCode] = useState(''),
    [sentFor, setSentFor] = useState(''),
    [left, setLeft] = useState(0);
  // 새 결제를 시작하면 번호가 바뀌어, 늦게 온 이전 거래 응답은 버림 / Ignore late responses for an older payment
  const seq = useRef(0);
  const current = history[history.length - 1]?.result;
  const auth = current?.authentication;
  // 판정 응답 시간은 결제 요청 응답만 사용하고, 뒤의 상태 조회와 섞지 않음 / Only the payment request counts as decision time
  const decided = history.find(h => h.label === REQUESTED)?.result;
  const isEmail = auth?.method === 'EMAIL_OTP';
  const sent = isEmail && !!auth?.challenge_id && sentFor === auth.challenge_id;

  const record = useCallback((label: string, result: PayResult) => {
    setError('');
    lastTransaction.save(result.transaction_id);
    setHistory(h => [...h, { label, at: new Date().toLocaleTimeString('ko-KR', { timeZone: 'Asia/Seoul' }), result }]);
  }, []);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await fn();
    } catch (e) {
      await explain(e);
    } finally {
      setBusy(false);
    }
  };
  const refresh = useCallback(
    async (label: string, id: number) => {
      const started = seq.current,
        result = await pay<PayResult>(`/transactions/${id}`);
      if (started === seq.current) record(label, result);
    },
    [record],
  );

  /** 오류를 사람이 읽을 문장으로 바꾸고 필요하면 상태 재조회 / Turn errors into plain messages, re-read status when needed */
  const explain = async (e: unknown) => {
    if (!(e instanceof PayError)) {
      setError((e as Error).message);
      return;
    }
    const d = e.detail as { code?: string; attempts_remaining?: number } | string;
    if (e.status === 422 && typeof d === 'object' && d?.code === 'INVALID_EMAIL_OTP') {
      setCode('');
      setError(`인증번호가 맞지 않습니다. 남은 기회 ${d.attempts_remaining}번`);
      return;
    }
    if (e.status === 503) {
      setError('인증 메일을 보내지 못했습니다. 남은 시간 안에 다시 보내기를 눌러 주세요.');
      return;
    }
    if (e.status === 409 && current) {
      setNotice('거래 상태가 바뀌어 다시 불러왔습니다.');
      await refresh('상태 다시 조회', current.transaction_id).catch(() => undefined);
      return;
    }
    setError(e.message);
  };

  // 새로고침하면 마지막 거래 상태를 다시 불러옴 / Restore the last transaction after a page refresh
  useEffect(() => {
    const id = lastTransaction.read();
    if (id) refresh('새로고침 후 조회', id).catch(lastTransaction.clear);
  }, [refresh]);

  // 남은 시간 표시, 0이 되면 서버 상태 재조회 / Countdown; re-read status when it hits zero
  useEffect(() => {
    if (!current || current.status !== 'AUTH_REQUIRED' || !auth?.expires_at) {
      setLeft(0);
      return;
    }
    setLeft(secondsLeft(auth.expires_at));
    const t = setInterval(() => {
      const s = secondsLeft(auth.expires_at);
      setLeft(s);
      if (s === 0) {
        clearInterval(t);
        refresh('시간 종료 후 조회', current.transaction_id).catch(explain);
      }
    }, 1000);
    return () => clearInterval(t);
  }, [current?.transaction_id, current?.status, auth?.expires_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = () =>
    run(async () => {
      seq.current++;
      setHistory([]);
      setCode('');
      setSentFor('');
      const value = Number(amount);
      let result: PayResult;
      try {
        result = await pay<PayResult>('/transactions', {
          method: 'POST',
          signal: AbortSignal.timeout(20000),
          headers: { 'Idempotency-Key': pendingKey(value) },
          body: JSON.stringify({ amount: value, currency: 'USD', features: {} }),
        });
      } catch (e) {
        // 4xx는 서버가 거절해 저장되지 않음 → 키를 버림. 그 밖에는 저장됐을 수 있으므로 키 유지
        // A 4xx was rejected and not stored; anything else may have been stored, so keep the key
        if (e instanceof PayError && e.status < 500) {
          clearPending();
          throw e;
        }
        throw new Error(
          '결제 결과를 받지 못했습니다. 같은 금액으로 다시 누르면 같은 결제로 확인하며, 두 번 결제되지 않습니다.',
        );
      }
      clearPending();
      record(REQUESTED, result);
    });
  /** 모의 인증 결과 보내기 / Send a mock PASS result */
  const mock = (result: MockResult) =>
    run(async () => {
      if (!current || !auth?.challenge_id) throw new Error('진행 중인 인증이 없습니다.');
      await pay(`/demo/pass/${current.transaction_id}/${auth.challenge_id}`, {
        method: 'POST',
        body: JSON.stringify({ result }),
      });
      await refresh(MOCK_RESULTS[result] + ' 후 조회', current.transaction_id);
    });
  /** 인증번호 보내기·다시 보내기 / Send or resend the email code */
  const sendCode = (retry: boolean) =>
    run(async () => {
      if (!current) return;
      const r = await pay<PayResult>(`/transactions/${current.transaction_id}/email/${retry ? 'retry' : 'send'}`, {
        method: 'POST',
      });
      setCode('');
      setSentFor(r.authentication?.challenge_id || '');
      record(retry ? '인증번호 다시 보냄' : '인증번호 보냄', r);
    });
  /** 인증번호 확인 / Verify the email code (앞자리 0을 지키려고 문자열로 보냄) */
  const verifyCode = () =>
    run(async () => {
      if (!current || !auth?.challenge_id) throw new Error('진행 중인 인증이 없습니다.');
      record(
        '인증번호 확인',
        await pay<PayResult>(`/transactions/${current.transaction_id}/email/verify`, {
          method: 'POST',
          body: JSON.stringify({ challenge_id: auth.challenge_id, code }),
        }),
      );
    });
  return {
    amount,
    setAmount,
    busy,
    error,
    notice,
    history,
    current,
    decided,
    isEmail,
    sent,
    code,
    setCode,
    left,
    submit,
    mock,
    sendCode,
    verifyCode,
  };
}
export type PaymentFlow = ReturnType<typeof usePaymentFlow>;
