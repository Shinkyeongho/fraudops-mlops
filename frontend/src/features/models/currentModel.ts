import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { startPolling, withTimeout } from '../../api/polling';

/** 운영 모델: Registry champion과 실제 서빙 버전 / Registry champion and the version being served */
export type CurrentModel = {
  model_name: string;
  registry_version: string | null;
  challenger_version?: string | null;
  serving: {
    instance: string;
    version: string;
    algorithm: string | null;
    feature_count: number;
    trained_at: string | null;
    validation_ap: number | null;
    validation_period: string | null;
  } | null;
};

/** 30초마다 다시 읽는다. 실패하면 이전 값을 남기지 않는다 / Polled every 30 s; a failure clears the old value */
export function useCurrentModel(api: Api, enabled: boolean) {
  const [model, setModel] = useState<CurrentModel>();
  useEffect(() => {
    if (!enabled) return;
    return startPolling(async signal => {
      try {
        const current = await api<CurrentModel>('/admin/models/current', { signal: withTimeout(signal, 10000) });
        if (!signal.aborted) setModel(current);
      } catch {
        if (!signal.aborted) setModel(undefined);
      }
    }, 30000);
  }, [api, enabled]);
  return enabled ? model : undefined;
}
