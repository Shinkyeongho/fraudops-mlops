import { DRIFT_PATH, fieldName, type DriftState } from '../drift/driftReport';
import type { Metric } from './pipeline';

/** 대시보드 "감시" 칸. 결과가 없으면 undefined / Dashboard stage card, undefined without a report */
export function driftMetric({ data }: DriftState): Metric | undefined {
  const report = data?.report;
  if (!report) return undefined;
  const measured = report.distribution.filter(d => d.state !== 'insufficient_data');
  const drifted = measured.filter(d => d.state === 'drifted');
  return {
    kind: 'live',
    tool: 'Airflow 감시 DAG',
    source: `GET ${DRIFT_PATH} · Run ID ${data.report_run_id}`,
    value: !measured.length ? '분포 판정 보류' : drifted.length ? `분포 변화 ${drifted.length}개` : '분포 기준 이내',
    note: drifted.length
      ? drifted.map(d => fieldName(d.field)).join(', ')
      : `판정 ${measured.length}/${report.distribution.length}개 · 모델 v${report.model_version}`,
    state: !measured.length ? 'idle' : drifted.length ? 'warn' : 'ok',
  };
}
