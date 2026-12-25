import { useState } from 'react';
import type { Api } from '../../api/client';
import { dateTime } from '../../shared/format';
import { DataTable } from '../../shared/tables';
import { LiveComparison } from './LiveComparison';
import { RETRAINING_REQUESTS, type RetrainingRun } from './runs';

const STATUS: Record<string, string> = {
  queued: '대기',
  running: '진행',
  success: '완료',
  completed: '완료',
  skipped: '생략',
  failed: '실패',
};
const REASON: Record<string, string> = {
  skipped_insufficient_labels: '학습 기준을 충족하지 못했습니다.',
  skipped_insufficient_evaluation_labels: '평가 구간의 확정 사기가 기준보다 적어 학습을 생략했습니다.',
  no_eligible_selected_transactions: '학습에 포함할 수 있는 선택 거래가 없습니다.',
};

/** 재학습 실행 이력과 고른 실행의 결과 / Run history and the opened result */
export function RunHistory({
  api,
  demo,
  runs,
  error,
}: {
  api: Api;
  demo: boolean;
  runs: RetrainingRun[];
  error: string;
}) {
  const [detail, setDetail] = useState<RetrainingRun>();
  const [detailError, setDetailError] = useState('');
  async function showResult(key: string) {
    setDetailError('');
    setDetail(undefined);
    try {
      setDetail(await api<RetrainingRun>(`${RETRAINING_REQUESTS}/${key}`));
    } catch (e) {
      setDetailError((e as Error).message);
    }
  }
  /** 결과를 열어 본 실행은 결과에 적힌 상태를 쓴다 / Prefer the opened result's own state */
  const stateText = (run: RetrainingRun) =>
    STATUS[detail?.key === run.key ? (detail.result?.state ?? run.state) : run.state] ?? run.state;
  return (
    <section className="o-card o-runs">
      <h2>재학습 실행 이력</h2>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {demo || !runs.length ? (
        <p className="o-muted">
          {demo ? '관리자 로그인 후 실제 실행을 확인할 수 있습니다.' : '조회된 재학습 요청이 없습니다.'}
        </p>
      ) : (
        <DataTable columns={['요청 ID · Run ID', '요청 시각', '요청 사유', '상태', '결과']}>
          {runs.map(run => (
            <tr key={run.key}>
              <td>
                {run.request_id}
                <br />
                <code>{run.dag_run_id}</code>
              </td>
              <td>{dateTime(run.as_of_time)}</td>
              <td>{run.reason}</td>
              <td>{stateText(run)}</td>
              <td>
                {['success', 'failed'].includes(run.state) && (
                  <button className="secondary" onClick={() => void showResult(run.key)}>
                    결과 보기
                  </button>
                )}
              </td>
            </tr>
          ))}
        </DataTable>
      )}
      {detailError && (
        <p className="error" role="alert">
          {detailError}
        </p>
      )}
      {detail && <RunResult run={detail} />}
      {detail?.result?.comparison && <LiveComparison run={detail} />}
    </section>
  );
}

function RunResult({ run }: { run: RetrainingRun }) {
  const { result } = run;
  return (
    <div className="notice" role="status">
      <p>
        <b>{run.dag_run_id}</b> · {STATUS[result?.state ?? run.state] ?? run.state}
      </p>
      <p>
        {result?.reason ? (REASON[result.reason] ?? result.reason) : 'Airflow에서 확인 가능한 상세 결과가 없습니다.'}
      </p>
      {result?.missing && (
        <p>
          부족한 거래 · 신규 확정 {result.missing.new_confirmed ?? '—'}건 · 학습셋 확정 사기{' '}
          {result.missing.train_fraud ?? '—'}건
        </p>
      )}
      {result?.recommended_candidate && <p>추천 후보 · {result.recommended_candidate}</p>}
    </div>
  );
}
