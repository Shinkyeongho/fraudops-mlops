import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { startPolling, withTimeout } from '../../api/polling';

export type Action = 'promote' | 'rollback';
export type Transition = {
  id: string;
  action: Action;
  state: string;
  requested_by: string;
  reason: string;
  expected_version: string;
  requested_version: string | null;
  previous_version: string | null;
  target_version: string | null;
  requested_at: string;
  finished_at: string | null;
  error: string | null;
};
export const TRANSITIONS_PATH = '/admin/models/transitions';
/** 아직 끝나지 않은 요청의 상태 / States of a request still in progress */
const IN_FLIGHT = ['queued', 'running', 'restoring'];
export const isInFlight = (transition: Transition) => IN_FLIGHT.includes(transition.state);

/** 전환 이력 5초 주기 조회 / Poll transition history every 5s */
export function useTransitions(api: Api, live: boolean) {
  const [state, setState] = useState<{ enabled: boolean; items: Transition[]; error: string }>({
    enabled: false,
    items: [],
    error: '',
  });
  useEffect(() => {
    if (!live) return;
    return startPolling(async signal => {
      try {
        const { enabled, items } = await api<{ enabled: boolean; items: Transition[] }>(TRANSITIONS_PATH, {
          signal: withTimeout(signal, 10000),
        });
        if (!signal.aborted) setState({ enabled, items, error: '' });
      } catch {
        if (!signal.aborted) setState(s => ({ ...s, error: '전환 이력을 조회할 수 없습니다.' }));
      }
    }, 5000);
  }, [api, live]);
  /** 다음 조회를 기다리지 않고 방금 접수한 요청을 보여 준다 / Show a new request before the next poll */
  const add = (transition: Transition) =>
    setState(s => ({
      ...s,
      items: s.items.some(item => item.id === transition.id) ? s.items : [transition, ...s.items],
    }));
  return { ...state, add };
}
