import { useRef } from 'react';

const newKey = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, '0')).join('');

/**
 * 같은 내용을 다시 보내면 같은 키를, 내용이 바뀌면 새 키를 준다. 접수된 뒤에는 clear()로 키를 버린다.
 * Same body, same key: a retry after a lost response is not stored twice. Call clear() once it is accepted.
 */
export function useIdempotencyKey() {
  const pending = useRef<{ body: string; key: string } | null>(null);
  return {
    headers(body: string) {
      if (pending.current?.body !== body) pending.current = { body, key: newKey() };
      return { 'Idempotency-Key': pending.current.key };
    },
    clear() {
      pending.current = null;
    },
  };
}
