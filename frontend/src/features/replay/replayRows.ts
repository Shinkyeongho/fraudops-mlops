/** 원본 거래 읽기와 결제 API로 보내기 / Read source rows and send them to the payment API */
import { PayError, pay, type PayResult } from '../payment/paymentApi';

export type Row = {
  source_id: number;
  day: number;
  amount: number;
  label: number;
  features: Record<string, unknown>;
  inj?: boolean;
};
/** 보낸 거래와 서버가 돌려준 판정 / A sent row and the server's decision */
export type Sent = { row: Row; id?: number; status?: string; score?: number | null; version?: string; error?: string };
const PAGE = 100;
const FRAUD_POOL = 200;

export async function readRows(offset: number): Promise<{ total: number; fraud: number; items: Row[] }> {
  const response = await fetch(`/replay-rows?offset=${offset}&limit=${PAGE}`);
  const body = await response.json();
  if (!response.ok) throw new Error(body.detail || '원본 거래를 못 읽었습니다.');
  return body;
}

/** 섞어 넣을 실제 사기 거래를 아무 위치에서나 가져온다 / Real fraud rows from a random position */
export async function readFraudRows(fraudTotal: number): Promise<Row[]> {
  const offset = Math.floor(Math.random() * Math.max(1, fraudTotal - 300));
  const response = await fetch(`/replay-rows?only=fraud&offset=${offset}&limit=${FRAUD_POOL}`);
  const { items } = (await response.json()) as { items: Row[] };
  return items.map(row => ({ ...row, inj: true }));
}

/** 정답(isFraud)은 보내지 않는다. 실패는 error에 담아 돌려준다 / The label is never sent; failures come back in `error` */
export async function send(row: Row, key: string): Promise<Sent> {
  try {
    const result = await pay<PayResult>('/transactions', {
      method: 'POST',
      headers: { 'Idempotency-Key': key },
      body: JSON.stringify({ amount: row.amount, currency: 'USD', features: row.features }),
    });
    return {
      row,
      id: result.transaction_id,
      status: result.status,
      score: result.risk_score,
      version: result.model_version ?? undefined,
    };
  } catch (e) {
    if (e instanceof PayError)
      return { row, error: `${e.status} ${typeof e.detail === 'string' ? e.detail : '결제 API 오류'}` };
    return { row, error: (e as Error).message };
  }
}
