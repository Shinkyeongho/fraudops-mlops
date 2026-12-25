import { useEffect, useState } from 'react';
import { startPolling, withTimeout } from '../../api/polling';

/** 샘플 자료. VITE_PIPELINE_URL을 주면 그 주소를 대신 읽는다 / Bundled sample unless VITE_PIPELINE_URL is set */
export const SAMPLE_FEED = '/pipeline.json';
export const FEED = import.meta.env.VITE_PIPELINE_URL?.trim() || SAMPLE_FEED;
const seconds = Number(import.meta.env.VITE_PIPELINE_REFRESH_SECONDS);
export const INTERVAL_SECONDS = Number.isInteger(seconds) && seconds >= 5 && seconds <= 3600 ? seconds : 30;

async function readFeed(url: string, signal: AbortSignal): Promise<unknown> {
  const endpoint = new URL(url, location.origin);
  if (endpoint.origin !== location.origin) throw Error('Invalid feed origin');
  const response = await fetch(endpoint, { cache: 'no-store', signal: withTimeout(signal, 8000) });
  if (!response.ok) throw Error('Unavailable');
  const data: unknown = await response.json();
  if (!data || typeof data !== 'object' || Array.isArray(data)) throw Error('Invalid feed');
  return data;
}

/** 단계 자료를 주기적으로 읽는다. 실패하면 이전 값을 남기지 않는다 / Poll the stage feed; a failure clears old values */
export function usePipelineFeed(demo: boolean) {
  const [result, setResult] = useState<{ data?: unknown; at?: number; failed: boolean }>({ failed: false });
  const [refresh, setRefresh] = useState(0);
  useEffect(
    () =>
      startPolling(async signal => {
        try {
          const data = await readFeed(demo ? SAMPLE_FEED : FEED, signal);
          if (!signal.aborted) setResult({ data, at: Date.now(), failed: false });
        } catch {
          if (!signal.aborted) setResult({ at: Date.now(), failed: true });
        }
      }, INTERVAL_SECONDS * 1000),
    [demo, refresh],
  );
  return { ...result, reload: () => setRefresh(r => r + 1) };
}
