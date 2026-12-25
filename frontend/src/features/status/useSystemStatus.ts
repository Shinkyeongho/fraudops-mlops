import { useCallback, useEffect, useRef, useState } from 'react';
import type { Api } from '../../api/client';
import { startPolling } from '../../api/polling';
import { CHECKS, HEALTH_CHECK_FAILED, SLOW_MS, duration, type Check, type CheckDef } from './checks';

export type SystemStatus = {
  checks: Check[];
  busy: boolean;
  checkedAt: number | null;
  recovered: string;
  run: () => Promise<void>;
};

const idle = ({ key, name, desc, api }: CheckDef, value: string): Check => ({
  key,
  name,
  desc,
  api,
  state: 'idle',
  value,
  ms: null,
  downSince: null,
});

/** 한 항목을 조회해 정상, 주의(느림), 중단으로 나눈다 / Run one check */
async function runCheck(def: CheckDef, api: Api, before?: Check): Promise<Check> {
  const base = idle(def, '');
  const startedAt = performance.now();
  try {
    const body = await api<unknown>(def.path);
    const ms = Math.round(performance.now() - startedAt);
    return { ...base, state: ms > SLOW_MS ? 'warn' : 'ok', value: def.read(body), ms };
  } catch (e) {
    const status = (e as { status?: number }).status;
    const unhealthy = e instanceof Error && e.message === HEALTH_CHECK_FAILED;
    const value = status ? `${status} 오류` : unhealthy ? '정상 상태 미확인' : '응답 없음';
    return { ...base, state: 'down', value, downSince: before?.downSince ?? Date.now() };
  }
}

/** 방금 중단에서 정상으로 돌아온 항목 / Checks that just recovered */
const recoveredText = (before: Check[], after: Check[]) =>
  after
    .flatMap(check => {
      const old = before.find(o => o.key === check.key);
      if (check.state !== 'ok' || old?.state !== 'down') return [];
      return `${check.name} 복구됨 (중단 ${duration(Date.now() - (old.downSince ?? Date.now()))})`;
    })
    .join(' · ');

/** 콘솔 전체에서 한 번만 돌리는 상태 검사 / Shared status polling for the console */
export function useSystemStatus(demo: boolean, api: Api): SystemStatus {
  const [checks, setChecks] = useState<Check[]>(() => CHECKS.map(def => idle(def, '확인 중…')));
  const [busy, setBusy] = useState(false),
    [checkedAt, setCheckedAt] = useState<number | null>(null),
    [recovered, setRecovered] = useState('');
  const previous = useRef<Check[]>([]);
  const run = useCallback(async () => {
    setBusy(true);
    const check = (def: CheckDef) => {
      const before = previous.current.find(c => c.key === def.key);
      return demo ? idle(def, '샘플 모드 (서버 없음)') : runCheck(def, api, before);
    };
    const results = await Promise.all(CHECKS.map(check));
    setRecovered(recoveredText(previous.current, results));
    previous.current = results;
    setChecks(results);
    setCheckedAt(Date.now());
    setBusy(false);
  }, [demo, api]);
  useEffect(() => startPolling(run, 30000), [run]);
  return { checks, busy, checkedAt, recovered, run };
}
