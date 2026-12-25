import { useCallback, useEffect, useState } from 'react';
import type { Api } from '../api/client';
import { mergeById } from '../api/pages';
import { startPolling } from '../api/polling';
import type { Alert, Page } from '../api/types';
import { sampleAlerts } from '../data/samples';

export type AlertInbox = {
  alerts: Alert[];
  read: (id: number) => Promise<void>;
  refresh: () => Promise<void>;
};

/** 콘솔 전체가 함께 보는 최근 알림. 20초마다 다시 읽는다 / Recent alerts shared by the console, polled every 20 s */
export function useAlertInbox(api: Api, demo: boolean, onError: (message: string) => void): AlertInbox {
  const [alerts, setAlerts] = useState<Alert[]>(demo ? sampleAlerts : []);
  const refresh = useCallback(async () => {
    if (demo) return;
    const page = await api<Page<Alert>>('/admin/alerts?unread_only=false&limit=25');
    setAlerts(mergeById([], page.items, alert => alert.alert_id));
  }, [demo, api]);
  useEffect(
    () =>
      startPolling(async signal => {
        try {
          await refresh();
        } catch (e) {
          if (!signal.aborted) onError((e as Error).message);
        }
      }, 20000),
    [refresh, onError],
  );
  const read = async (id: number) => {
    if (demo) {
      const readAt = new Date().toISOString();
      setAlerts(items => items.map(a => (a.alert_id === id ? { ...a, read_at: a.read_at || readAt } : a)));
      return;
    }
    await api(`/admin/alerts/${id}/read`, { method: 'POST' });
    await refresh();
  };
  return { alerts, read, refresh };
}
