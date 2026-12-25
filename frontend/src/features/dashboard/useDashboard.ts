import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { withTimeout } from '../../api/polling';
import type { Dashboard, Page, Transaction } from '../../api/types';

const BUSY_MS = 5000;
const QUIET_MS = 20000;
const today = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul' }).format(new Date());

/** 선택일 집계와 최근 거래 100건 / Daily summary and the latest 100 transactions */
export function useDashboard(api: Api, demo: boolean) {
  const [day, setDay] = useState(today),
    [data, setData] = useState<Dashboard | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [updated, setUpdated] = useState<string | null>(null);
  const [latest, setLatest] = useState<Transaction[]>([]);
  const [live, setLive] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (demo || !day) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    // 새 거래가 들어오는 중이면 5초, 조용하면 20초마다 읽음. 탭으로 돌아오면 바로 읽음
    // 5 s while new transactions keep arriving, 20 s when quiet; re-read at once when the tab becomes visible
    let lastTop = -1,
      fast = false;
    const controller = new AbortController();
    async function poll() {
      clearTimeout(timer);
      setBusy(true);
      const init = { signal: withTimeout(controller.signal, 15000) };
      try {
        const [summary, page] = await Promise.all([
          api<Dashboard>(`/admin/dashboard?day=${day}`, init),
          api<Page<Transaction>>('/admin/transactions?limit=100', init),
        ]);
        if (!active) return;
        setData(summary);
        setLatest(page.items);
        const top = page.items[0]?.transaction_id ?? -1;
        fast = lastTop !== -1 && top !== lastTop;
        lastTop = top;
        setLive(fast);
        setUpdated(new Date().toISOString());
        setError('');
      } catch (e) {
        if (active) setError('집계와 최근 거래 갱신 실패 · ' + (e as Error).message);
      } finally {
        if (active) {
          setBusy(false);
          timer = setTimeout(poll, fast ? BUSY_MS : QUIET_MS);
        }
      }
    }
    const onShow = () => {
      if (document.visibilityState === 'visible') void poll();
    };
    document.addEventListener('visibilitychange', onShow);
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
      document.removeEventListener('visibilitychange', onShow);
    };
  }, [day, api, demo, revision]);
  const pickDay = (value: string) => {
    if (!value || value === day) return;
    setDay(value);
    setData(null);
    setUpdated(null);
  };
  return {
    day,
    pickDay,
    summary: data,
    latest,
    /** 새 거래가 들어오는 중 / New transactions are arriving */
    live,
    busy,
    updated,
    error,
    setError,
    reload: () => setRevision(v => v + 1),
  };
}
