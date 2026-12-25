/**
 * 운영 감시 결과 조회 / Operational drift report
 * - 입력 / Input: GET /admin/monitoring/drift (감시 DAG fraudops_drift_monitor의 최신 성공 결과)
 */
import { useEffect, useState } from 'react';
import type { Api } from '../../api/client';
import { startPolling, withTimeout } from '../../api/polling';

export type Window = { start: string; end: string; rows: number };
export type Distribution = {
  field: string;
  method: string;
  value: number | null;
  threshold: number | null;
  state: 'stable' | 'drifted' | 'insufficient_data';
};
export type RecallPoint = {
  window: Window;
  confirmed_rows: number;
  confirmed_fraud: number;
  recall_at_71: number | null;
  recall_at_81: number | null;
  state: 'available' | 'label_pending' | 'insufficient_labels';
};
export type DriftReport = {
  model_version: string;
  baseline: Window;
  current: Window;
  distribution: Distribution[];
  recall_trend: RecallPoint[];
};
type DriftResponse = {
  status: 'available' | 'awaiting_result';
  latest_run: { dag_run_id: string; state: string } | null;
  report_run_id: string | null;
  report: DriftReport | null;
};
export type DriftState = { data?: DriftResponse; error?: string };

export const DRIFT_PATH = '/admin/monitoring/drift';
const ERROR_TEXT: Record<number, string> = {
  404: '이 서버에는 감시 결과 API가 없습니다. 백엔드 버전을 확인해 주세요.',
  502: 'Airflow 응답 또는 감시 결과 형식이 올바르지 않습니다.',
  503: '서버에 Airflow가 연결되지 않아 감시 결과를 읽지 못했습니다.',
};
const FIELD: Record<string, string> = {
  risk_score: '위험 점수',
  amount: '거래 금액',
  transaction_amount: '거래 금액',
  TransactionAmt: '거래 금액',
};
export const fieldName = (field: string) => FIELD[field] ?? field;

/** 감시 결과를 1분마다 다시 읽음 / Poll the latest report every minute */
export function useDriftReport(api: Api, enabled: boolean): DriftState {
  const [state, setState] = useState<DriftState>({});
  useEffect(() => {
    if (!enabled) return;
    return startPolling(async signal => {
      try {
        const data = await api<DriftResponse>(DRIFT_PATH, { signal: withTimeout(signal, 15000) });
        if (!signal.aborted) setState({ data });
      } catch (e) {
        const status = (e as { status?: number }).status ?? 0;
        const error = ERROR_TEXT[status] ?? '감시 결과를 불러오지 못했습니다. 잠시 후 다시 조회합니다.';
        if (!signal.aborted) setState({ error });
      }
    }, 60000);
  }, [api, enabled]);
  return enabled ? state : {};
}
