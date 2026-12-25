/**
 * 운영 감시 결과 카드 / Operational drift report card
 * - Run ID, 비교 기간, 금액·점수 등 분포 변화, 확정 라벨 기준 재현율
 * - 값이 없으면 0으로 바꾸지 않고 "판정 보류"·"라벨 대기"로 표시 / Missing values are never shown as zero
 */
import { count, dateTime, percent } from '../../shared/format';
import { CardHeader } from '../../shared/headings';
import { DataTable } from '../../shared/tables';
import { Source, Tag } from '../../shared/tags';
import {
  DRIFT_PATH,
  fieldName,
  type Distribution,
  type DriftReport,
  type DriftState,
  type RecallPoint,
  type Window,
} from './driftReport';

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
const HEADING_STYLE = { margin: '22px 0 10px' };
const period = (w: Window) => `${dateTime(w.start)} ~ ${dateTime(w.end)}`;
const rate = (value: number | null) => (value == null ? '—' : percent(value));

/** 금액, 점수를 먼저 보여 준다 / Amount and score first */
const FIRST = ['거래 금액', '위험 점수'];
const order = (d: Distribution) => {
  const i = FIRST.indexOf(fieldName(d.field));
  return i < 0 ? FIRST.length : i;
};

/** 드리프트 화면의 운영 감시 결과 카드 / Report card on the drift page */
export function DriftMonitorCard({ demo, state: { data, error } }: { demo: boolean; state: DriftState }) {
  const report = data?.report,
    latest = data?.latest_run;
  return (
    <section className="o-card">
      <CardHeader title="운영 감시 결과">
        {data ? (
          <Tag kind="live" title={`GET ${DRIFT_PATH}`} />
        ) : (
          <Tag kind="backend">{demo ? '샘플 모드' : error ? '미확인' : '조회 중'}</Tag>
        )}
      </CardHeader>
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
          <ReportPeriods runId={data.report_run_id} report={report} />
          {latest && latest.dag_run_id !== data.report_run_id && (
            <p className="o-note">
              최근 실행 {latest.dag_run_id}은(는) {RUN[latest.state] ?? latest.state} 상태입니다. 아래는 그 전에 성공한
              실행의 결과입니다.
            </p>
          )}
          <DistributionTable rows={report.distribution} />
          <RecallTable rows={report.recall_trend} />
        </>
      )}
      <Source>GET {DRIFT_PATH} · 감시 DAG fraudops_drift_monitor의 최신 성공 실행 · 1분마다 갱신</Source>
    </section>
  );
}

function ReportPeriods({ runId, report }: { runId: string | null; report: DriftReport }) {
  return (
    <dl className="o-dl">
      <dt>Run ID</dt>
      <dd className="mono">{runId}</dd>
      <dt>모델</dt>
      <dd>v{report.model_version}</dd>
      <dt>기준 기간</dt>
      <dd>
        {period(report.baseline)} · {count(report.baseline.rows)}건
      </dd>
      <dt>비교 기간</dt>
      <dd>
        {period(report.current)} · {count(report.current.rows)}건
      </dd>
    </dl>
  );
}

function DistributionTable({ rows }: { rows: Distribution[] }) {
  return (
    <>
      <h3 style={HEADING_STYLE}>분포 변화 · 라벨 없이 확인</h3>
      <DataTable columns={['항목', '계산 방법', '변화량', '기준값', '판정']}>
        {[...rows]
          .sort((a, b) => order(a) - order(b))
          .map(d => (
            <tr key={d.field + d.method}>
              <td>
                {fieldName(d.field)}
                {fieldName(d.field) !== d.field && <small className="o-muted"> {d.field}</small>}
              </td>
              <td>{d.method.toUpperCase()}</td>
              <td>{d.value == null ? '—' : d.value.toFixed(4)}</td>
              <td>{d.threshold ?? '미설정'}</td>
              <td>{d.state === 'drifted' ? <b>{DIST[d.state]}</b> : DIST[d.state]}</td>
            </tr>
          ))}
      </DataTable>
    </>
  );
}

function RecallTable({ rows }: { rows: RecallPoint[] }) {
  return (
    <>
      <h3 style={HEADING_STYLE}>재현율 · 확정 라벨 기준</h3>
      <DataTable
        columns={['기간', '거래 수', '확정 라벨', '확정 사기', '71점 이상 재현율', '81점 이상 재현율', '상태']}
      >
        {rows.map(r => (
          <tr key={r.window.start}>
            <td>{period(r.window)}</td>
            <td>{count(r.window.rows)}</td>
            <td>{count(r.confirmed_rows)}</td>
            <td>{count(r.confirmed_fraud)}</td>
            <td>{rate(r.recall_at_71)}</td>
            <td>{rate(r.recall_at_81)}</td>
            <td>{RECALL[r.state]}</td>
          </tr>
        ))}
      </DataTable>
    </>
  );
}
