/**
 * 결제 판정 흐름 확인 화면: 금액 입력 → 결제 요청 → 추가 인증 → 최종 결과 / Payment decision flow check
 * - 입력 / Input: 금액(USD). 모의 점수 서버에서는 금액이 곧 점수(75 → 75점), 실제 모델은 입력 전체로 점수 계산
 * - 출력 / Output: 같은 거래 ID의 판정 전후 상태
 * - 추가 인증 방식은 서버 응답(authentication.method)을 따름 / Auth method follows the server response
 *   · EMAIL_OTP: 인증번호 보내기 → 6자리 입력·남은 시간 → 만료 시 한 번 재발송 → 결과 (docs/email-checkout.md)
 *   · PASS_MOCK: 모의 인증 성공·실패·불가 버튼 (화면 검증용)
 * - 결과를 못 받은 결제는 같은 Idempotency-Key로 다시 보내 한 건으로 처리 / Unconfirmed payments are retried with the same key
 * - 응답 시간: 브라우저가 요청을 보낸 뒤 응답 본문을 다 받을 때까지 / Response time from send to full body
 * - 결제 키·시연 토큰은 개발 서버(/pay 프록시)가 붙이며 브라우저 코드에는 없음 / Keys and tokens are added by the dev proxy
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Mail, RotateCw, ShieldAlert, ShieldCheck, Send } from 'lucide-react';

type Auth = {
  method: string;
  status: string;
  attempt: number;
  expires_at: string | null;
  challenge_id?: string;
  email_hint?: string;
} | null;
type PayResult = {
  transaction_id: number;
  risk_score: number | null;
  status: string;
  reason: string;
  model_version: string | null;
  policy_version: string | null;
  authentication: Auth;
};

const STATUS: Record<string, string> = {
  PROCEED: '정상 진행',
  AUTH_REQUIRED: '추가 본인 확인 필요',
  AUTH_RETRY_AVAILABLE: '인증 시간 만료 · 재발송 가능',
  BLOCKED: '차단',
  HELD: '보류',
};
const REASON: Record<string, string> = {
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
const SAVED = 'fraudops.paymentCheck.tx';
/** 결과를 아직 모르는 결제의 금액과 키. 새로고침해도 남도록 탭 저장소에 둠 / Unconfirmed payment, kept across a page refresh */
const PENDING = 'fraudops.paymentCheck.pending';
function pendingKey(amount: number): string {
  try {
    const saved = JSON.parse(sessionStorage.getItem(PENDING) || 'null') as { amount: number; key: string } | null;
    if (saved?.key && saved.amount === amount) return saved.key;
  } catch {
    /* 저장값이 깨졌으면 새 키 / Unreadable value: use a new key */
  }
  const key = crypto.randomUUID();
  sessionStorage.setItem(PENDING, JSON.stringify({ amount, key }));
  return key;
}

/** 서버 오류: 상태 코드와 detail을 그대로 보관 / Server error keeping status and detail */
class PayError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(`${status} ${typeof detail === 'string' ? detail : JSON.stringify(detail)}`);
  }
}

/** 응답별 걸린 시간(ms) / Measured milliseconds per response */
const elapsed = new WeakMap<object, number>();
const took = (result: object) => {
  const ms = elapsed.get(result);
  return ms == null ? '—' : `${ms.toLocaleString('en-US')}ms`;
};

/** /pay 프록시로 결제 API 호출 / Call the payment API through the /pay proxy */
async function pay<T>(path: string, init: RequestInit = {}): Promise<T> {
  const started = performance.now();
  const r = await fetch('/pay' + path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init.headers || {}) },
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new PayError(r.status, body.detail ?? body);
  if (body && typeof body === 'object') elapsed.set(body, Math.round(performance.now() - started));
  return body as T;
}

/** 남은 초 계산 / Seconds left until expires_at */
const secondsLeft = (at?: string | null) => (at ? Math.max(0, Math.ceil((Date.parse(at) - Date.now()) / 1000)) : 0);
const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;

/** 결제 판정 흐름 확인 패널 / Payment decision flow panel */
export function PaymentCheck() {
  const [amount, setAmount] = useState('75'),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState('');
  const [history, setHistory] = useState<{ label: string; at: string; result: PayResult }[]>([]);
  const [code, setCode] = useState(''),
    [sentFor, setSentFor] = useState(''),
    [left, setLeft] = useState(0);
  // 새 결제를 시작하면 번호가 바뀌어, 늦게 온 이전 거래 응답은 버림 / Ignore late responses for an older payment
  const seq = useRef(0);
  const current = history[history.length - 1]?.result;
  const auth = current?.authentication;
  // 판정 응답 시간은 결제 요청 응답만 사용하고, 뒤의 상태 조회와 섞지 않음 / Only the payment request counts as decision time
  const decided = history.find(h => h.label === '결제 요청')?.result;
  const isEmail = auth?.method === 'EMAIL_OTP';
  const sent = isEmail && !!auth?.challenge_id && sentFor === auth.challenge_id;

  const record = useCallback((label: string, result: PayResult) => {
    setError('');
    sessionStorage.setItem(SAVED, String(result.transaction_id));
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
    const id = Number(sessionStorage.getItem(SAVED));
    if (id) refresh('새로고침 후 조회', id).catch(() => sessionStorage.removeItem(SAVED));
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
          sessionStorage.removeItem(PENDING);
          throw e;
        }
        throw new Error(
          '결제 결과를 받지 못했습니다. 같은 금액으로 다시 누르면 같은 결제로 확인하며, 두 번 결제되지 않습니다.',
        );
      }
      sessionStorage.removeItem(PENDING);
      record('결제 요청', result);
    });
  /** 모의 인증 결과 보내기 / Send a mock PASS result */
  const mock = (result: 'verified' | 'failed' | 'unavailable') =>
    run(async () => {
      if (!current || !auth?.challenge_id) throw new Error('진행 중인 인증이 없습니다.');
      await pay(`/demo/pass/${current.transaction_id}/${auth.challenge_id}`, {
        method: 'POST',
        body: JSON.stringify({ result }),
      });
      await refresh(
        { verified: '인증 성공', failed: '인증 실패', unavailable: '인증 불가' }[result] + ' 후 조회',
        current.transaction_id,
      );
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
        {['30', '60', '75', '81'].map(v => (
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
      {current && (
        <div className="card-input">
          <h2>
            {current.status === 'BLOCKED' ? <ShieldAlert size={18} /> : <ShieldCheck size={18} />} 거래 #
            {current.transaction_id} · {STATUS[current.status] || current.status}
          </h2>
          <p>
            위험 점수 {current.risk_score === null ? '없음' : Math.floor(current.risk_score)}점 ·{' '}
            {REASON[current.reason] || current.reason}
            {decided && (
              <>
                {' '}
                · 판정 응답 시간 <b>{took(decided)}</b>
              </>
            )}
          </p>

          {current.status === 'AUTH_REQUIRED' && isEmail && (
            <>
              <div className="notice">
                등록된 메일 {auth?.email_hint || ''}로 6자리 인증번호를 보냅니다. 맞게 입력하면 같은 거래 #
                {current.transaction_id}로 결제가 이어집니다. 남은 시간 <b>{mmss(left)}</b>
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
          )}
          {current.status === 'AUTH_RETRY_AVAILABLE' && (
            <>
              <div className="notice">인증 시간이 지났습니다. 인증번호를 한 번 더 받을 수 있습니다.</div>
              <div className="actions">
                <button className="primary" disabled={busy} onClick={() => sendCode(true)}>
                  <RotateCw size={14} />
                  인증번호 다시 보내기
                </button>
              </div>
            </>
          )}
          {current.status === 'AUTH_REQUIRED' && !isEmail && (
            <>
              <div className="notice">
                추가 본인 확인이 필요합니다. 인증을 마치면 같은 거래 #{current.transaction_id}로 결제가 이어집니다.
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
          )}
          {current.status === 'PROCEED' && current.authentication && (
            <div className="notice">본인 확인이 끝나 결제가 진행되었습니다.</div>
          )}
          {current.status === 'BLOCKED' && (
            <div className="error">이 결제는 차단되었습니다. 결제를 진행할 수 없습니다.</div>
          )}
        </div>
      )}
      {history.length > 0 && (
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
              {history.map((h, i) => (
                <tr key={i}>
                  <td>{h.label}</td>
                  <td>{h.at}</td>
                  <td>#{h.result.transaction_id}</td>
                  <td>{h.result.risk_score === null ? '없음' : Math.floor(h.result.risk_score)}</td>
                  <td>{STATUS[h.result.status] || h.result.status}</td>
                  <td>{h.result.reason}</td>
                  <td>
                    {h.result.authentication
                      ? `${h.result.authentication.method} · ${h.result.authentication.status} · ${h.result.authentication.attempt}회차`
                      : '해당 없음'}
                  </td>
                  <td>{took(h.result)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
