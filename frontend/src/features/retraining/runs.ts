/** 재학습 실행과 비교 결과 조회 / Retraining runs and their comparison results */
import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { startPolling, withTimeout } from '../../api/polling';

export type Matrix = { tn: number; fp: number; fn: number; tp: number };
type ScorePolicy = { policy_version?: string; signal?: number; auth?: number; block?: number; source?: string };
export type Counts = {
  fraud_below_71?: number;
  fraud_below_71_amount?: string | null;
  normal_blocked?: number;
  pass_requests?: number;
  fraud_below_auth?: number;
  fraud_below_auth_amount?: string | null;
  confusion_matrices?: { at_71?: Matrix; at_81?: Matrix; at_auth?: Matrix; at_block?: Matrix };
  metrics?: { pr_auc?: number; at_block?: { recall: number; precision: number } };
};
type Check = { name: string; actual: string; passed: boolean };
type Candidate = { pr_auc?: number; selection_ap?: number; checks?: Check[]; policy_counts: Counts };
export type Comparison = {
  evaluation_rows?: number;
  evaluation_fraud?: number;
  reference_version?: string;
  reference_algorithm?: string;
  reference: Counts;
  candidate?: Counts;
  candidates?: Record<string, Candidate>;
  decision?: string;
  selected?: string | null;
  reason?: string;
  score_policy?: ScorePolicy;
};
export type RetrainingRun = {
  key: string;
  request_id: string;
  dag_run_id: string;
  state: string;
  reason: string;
  as_of_time: string;
  result?: {
    state: string;
    reason: string;
    missing?: { new_confirmed?: number; train_fraud?: number };
    recommended_candidate?: string;
    comparison?: Comparison | null;
    score_policy?: ScorePolicy;
    comparison_context?: { evaluation_start: string; evaluation_end: string; data_source: string };
  };
};
export const RETRAINING_REQUESTS = '/admin/retraining/requests';
export type LatestComparison = { run?: RetrainingRun; message: string };

const BATCH = 4;
const LOADING: LatestComparison = { message: '비교 결과 조회 중…' };

/** 성공한 실행을 최근 것부터 4개씩 열어, 비교 결과가 있는 첫 실행을 찾는다 / Find the newest run with a comparison */
async function findLatestComparison(api: Api, signal: AbortSignal): Promise<LatestComparison> {
  const init = { signal: withTimeout(signal, 15000) };
  const { items } = await api<{ items: RetrainingRun[] }>(RETRAINING_REQUESTS, init);
  const completed = items.filter(run => run.state === 'success');
  let hadError = false;
  for (let index = 0; index < completed.length && !signal.aborted; index += BATCH) {
    const details = await Promise.allSettled(
      completed.slice(index, index + BATCH).map(run => api<RetrainingRun>(`${RETRAINING_REQUESTS}/${run.key}`, init)),
    );
    hadError ||= details.some(item => item.status === 'rejected');
    const match = details.find(item => item.status === 'fulfilled' && item.value.result?.comparison?.reference);
    if (match?.status === 'fulfilled') return { run: match.value, message: '' };
  }
  return {
    message: hadError ? '일부 재학습 결과를 조회하지 못했습니다.' : '최근 요청에 완료된 비교 결과가 없습니다.',
  };
}

export function useLatestComparison(api: Api, enabled: boolean): LatestComparison {
  const [state, setState] = useState(LOADING);
  useEffect(() => {
    if (!enabled) return;
    setState(LOADING);
    return startPolling(async signal => {
      let next: LatestComparison;
      try {
        next = await findLatestComparison(api, signal);
      } catch {
        next = { message: '재학습 비교 결과를 조회할 수 없습니다.' };
      }
      if (!signal.aborted) setState(next);
    }, 30000);
  }, [api, enabled]);
  return enabled ? state : { message: '샘플 모드 · 고정 백테스트' };
}
