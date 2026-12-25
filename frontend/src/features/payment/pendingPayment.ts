/** 결과를 아직 모르는 결제의 금액과 키. 새로고침해도 남도록 탭 저장소에 둠 / Unconfirmed payment, kept across a page refresh */
const PENDING = 'fraudops.paymentCheck.pending';
export function pendingKey(amount: number): string {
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
/** 결과를 알게 되면 키를 버린다 / Forget the key once the outcome is known */
export const clearPending = () => sessionStorage.removeItem(PENDING);

/** 마지막으로 본 거래. 새로고침하면 이 거래를 다시 조회한다 / Last transaction, restored after a refresh */
const SAVED = 'fraudops.paymentCheck.tx';
export const lastTransaction = {
  read: () => Number(sessionStorage.getItem(SAVED)),
  save: (id: number) => sessionStorage.setItem(SAVED, String(id)),
  clear: () => sessionStorage.removeItem(SAVED),
};
