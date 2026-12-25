/**
 * 운영 감시 결과 카드와 대시보드 요약 / Operational drift report card and dashboard summary
 * - 입력 / Input: GET /admin/monitoring/drift (감시 DAG fraudops_drift_monitor의 최신 성공 결과)
 * - 출력 / Output: Run ID, 비교 기간, 금액·점수 등 분포 변화, 확정 라벨 기준 재현율
 * - 값이 없으면 0으로 바꾸지 않고 "판정 보류"·"라벨 대기"로 표시 / Missing values are never shown as zero
 */
import { useEffect, useState } from 'react';
import type { Metric } from './pipeline';
import { dateTime } from './api';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
type Window = { start: string; end: string; rows: number };
type Distribution = {
  field: string;
  method: string;
  value: number | null;
  threshold: number | null;
  state: 'stable' | 'drifted' | 'insufficient_data';
};
type RecallPoint = {
  window: Window;
  confirmed_rows: number;
  confirmed_fraud: number;
  recall_at_71: number | null;
  recall_at_81: number | null;
  state: 'available' | 'label_pending' | 'insufficient_labels';
};
type Report = {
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
  report: Report | null;
};
export type DriftState = { data?: DriftResponse; error?: string };

export const DRIFT_PATH = '/admin/monitoring/drift';
const FIELD: Record<string, string> = {
  risk_score: '위험 점수',
  amount: '거래 금액',
  transaction_amount: '거래 금액',
  TransactionAmt: '거래 금액',
};
const FIRST = ['거래 금액', '위험 점수'];
const RUN: Record<string, string> = { queued: '대기 중', running: '실행 중', success: '성공', failed: '실패' };
const DIST: Record<Distribution['state'], string> = {
  stable: '기준 이내',
  drifted: '변화 감지',
  insufficient_data: '판정 보류',
};
const RECALL: Record<RecallPoint['state'], string> = {
  available: '계산됨',
  label_pending: '라벨 대기',
  insufficient_labels: '라벨 부족',
};
const name = (field: string) => FIELD[field] ?? field;
const num = (n: number) => n.toLocaleString('en-US');
const period = (w: Window) => `${dateTime(w.start)} ~ ${dateTime(w.end)}`;
const rate = (v: number | null) => (v == null ? '—' : `${(v * 100).toFixed(1)}%`);

/** 감시 결과를 1분마다 다시 읽음 / Poll the latest report every minute */
export function useDriftReport(api: Api, enabled: boolean): DriftState {
  const [state, setState] = useState<DriftState>({});
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const data = await api<DriftResponse>(DRIFT_PATH, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]),
        });
        if (!controller.signal.aborted) setState({ data });
      } catch (e) {
        const status = (e as { status?: number }).status;
        const error =
          status === 404
            ? '이 서버에는 감시 결과 API가 없습니다. 백엔드 버전을 확인해 주세요.'
            : status === 503
              ? '서버에 Airflow가 연결되지 않아 감시 결과를 읽지 못했습니다.'
              : status === 502
                ? 'Airflow 응답 또는 감시 결과 형식이 올바르지 않습니다.'
                : '감시 결과를 불러오지 못했습니다. 잠시 후 다시 조회합니다.';
        if (!controller.signal.aborted) setState({ error });
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 60000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, enabled]);
  return enabled ? state : {};
}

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
      ? drifted.map(d => name(d.field)).join(', ')
      : `판정 ${measured.length}/${report.distribution.length}개 · 모델 v${report.model_version}`,
    state: !measured.length ? 'idle' : drifted.length ? 'warn' : 'ok',
  };
}

/** 드리프트 화면의 운영 감시 결과 카드 / Report card on the drift page */
export function DriftMonitorCard({ demo, state: { data, error } }: { demo: boolean; state: DriftState }) {
  const report = data?.report,
    latest = data?.latest_run;
  const tag = data ? (
    <span className="o-tag live" title={`GET ${DRIFT_PATH}`}>
      연결됨
    </span>
  ) : (
    <span className="o-tag backend">{demo ? '샘플 모드' : error ? '미확인' : '조회 중'}</span>
  );
  const order = (d: Distribution) => {
    const i = FIRST.indexOf(name(d.field));
    return i < 0 ? FIRST.length : i;
  };
  return (
    <section className="o-card">
      <div className="o-hd">
        <h2>운영 감시 결과</h2>
        {tag}
      </div>
      {!report ? (
        <div className="o-empty">
          {demo
            ? '샘플 모드에서는 서버를 조회하지 않습니다. 로그인하면 최신 감시 결과를 보여 줍니다.'
            : (error ??
              (!data
                ? '감시 결과 조회 중…'
                : latest
                  ? `아직 완료된 감시 결과가 없습니다. 최근 실행 ${latest.dag_run_id} · ${RUN[latest.state] ?? latest.state}`
                  : '아직 감시 DAG를 실행한 기록이 없습니다. 실행이 끝나면 여기에 결과가 나옵니다.'))}
        </div>
      ) : (
        <>
          <dl className="o-dl">
            <dt>Run ID</dt>
            <dd className="mono">{data.report_run_id}</dd>
            <dt>모델</dt>
            <dd>v{report.model_version}</dd>
            <dt>기준 기간</dt>
            <dd>
              {period(report.baseline)} · {num(report.baseline.rows)}건
            </dd>
            <dt>비교 기간</dt>
            <dd>
              {period(report.current)} · {num(report.current.rows)}건
            </dd>
          </dl>
          {latest && latest.dag_run_id !== data.report_run_id && (
            <p className="o-note">
              최근 실행 {latest.dag_run_id}은(는) {RUN[latest.state] ?? latest.state} 상태입니다. 아래는 그 전에 성공한
              실행의 결과입니다.
            </p>
          )}
          <h3 style={{ margin: '22px 0 10px' }}>분포 변화 · 라벨 없이 확인</h3>
          <div className="o-table">
            <table>
              <thead>
                <tr>
                  <th>항목</th>
                  <th>계산 방법</th>
                  <th>변화량</th>
                  <th>기준값</th>
                  <th>판정</th>
                </tr>
              </thead>
              <tbody>
                {[...report.distribution]
                  .sort((a, b) => order(a) - order(b))
                  .map(d => (
                    <tr key={d.field + d.method}>
                      <td>
                        {name(d.field)}
                        {name(d.field) !== d.field && <small className="o-muted"> {d.field}</small>}
                      </td>
                      <td>{d.method.toUpperCase()}</td>
                      <td>{d.value == null ? '—' : d.value.toFixed(4)}</td>
                      <td>{d.threshold ?? '미설정'}</td>
                      <td>{d.state === 'drifted' ? <b>{DIST[d.state]}</b> : DIST[d.state]}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
          <h3 style={{ margin: '22px 0 10px' }}>재현율 · 확정 라벨 기준</h3>
          <div className="o-table">
            <table>
              <thead>
                <tr>
                  <th>기간</th>
                  <th>거래 수</th>
                  <th>확정 라벨</th>
                  <th>확정 사기</th>
                  <th>71점 이상 재현율</th>
                  <th>81점 이상 재현율</th>
                  <th>상태</th>
                </tr>
              </thead>
              <tbody>
                {report.recall_trend.map(r => (
                  <tr key={r.window.start}>
                    <td>{period(r.window)}</td>
                    <td>{num(r.window.rows)}</td>
                    <td>{num(r.confirmed_rows)}</td>
                    <td>{num(r.confirmed_fraud)}</td>
                    <td>{rate(r.recall_at_71)}</td>
                    <td>{rate(r.recall_at_81)}</td>
                    <td>{RECALL[r.state]}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="o-source">
        출처 · GET {DRIFT_PATH} · 감시 DAG fraudops_drift_monitor의 최신 성공 실행 · 1분마다 갱신
      </p>
    </section>
  );
}
