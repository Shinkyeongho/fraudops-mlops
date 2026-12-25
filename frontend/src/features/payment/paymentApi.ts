/** 결제 API(/pay). 키와 시연 토큰은 개발 서버가 붙인다 / Payment API; the dev proxy adds keys and tokens */
type Auth = {
  method: string;
  status: string;
  attempt: number;
  expires_at: string | null;
  challenge_id?: string;
  email_hint?: string;
} | null;
export type PayResult = {
  transaction_id: number;
  risk_score: number | null;
  status: string;
  reason: string;
  model_version: string | null;
  policy_version: string | null;
  authentication: Auth;
};

/** 서버 오류: 상태 코드와 detail을 그대로 보관 / Server error keeping status and detail */
export class PayError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(`${status} ${typeof detail === 'string' ? detail : JSON.stringify(detail)}`);
  }
}

/** 응답별 걸린 시간(ms) / Measured milliseconds per response */
const elapsed = new WeakMap<object, number>();
export const took = (result: object) => {
  const ms = elapsed.get(result);
  return ms == null ? '—' : `${ms.toLocaleString('en-US')}ms`;
};

/** /pay 프록시로 결제 API 호출 / Call the payment API through the /pay proxy */
export async function pay<T>(path: string, init: RequestInit = {}): Promise<T> {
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
