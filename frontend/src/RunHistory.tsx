import { useEffect, useRef, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { ApiError, dateTime } from './api';
import { LiveComparison, RETRAINING_REQUESTS as REQUESTS, type RetrainingRun as Run } from './LiveModelMetrics';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
export type ReviewSelection = { ids: number[]; toggle: (id: number) => void };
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

export function RetrainingReview({
  api,
  demo,
  children,
}: {
  api: Api;
  demo: boolean;
  children: (selection?: ReviewSelection) => ReactNode;
}) {
  const [ids, setIds] = useState<number[]>([]);
  const [reason, setReason] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');
  const [accepted, setAccepted] = useState('');
  const [runs, setRuns] = useState<Run[]>([]);
  const [historyError, setHistoryError] = useState('');
  const [detail, setDetail] = useState<Run>();
  const [detailError, setDetailError] = useState('');
  const pending = useRef<{ body: string; key: string } | null>(null);

  useEffect(() => {
    if (demo) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const page = await api<{ items: Run[] }>(REQUESTS);
        if (!stopped) {
          setRuns(page.items);
          setHistoryError('');
        }
      } catch (error) {
        if (!stopped) setHistoryError((error as Error).message);
      }
      if (!stopped) timer = setTimeout(load, 10000);
    }
    void load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [api, demo]);

  function toggle(id: number) {
    setIds(current =>
      current.includes(id)
        ? current.filter(selected => selected !== id)
        : current.length < 100
          ? [...current, id]
          : current,
    );
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (demo || submitting || !ids.length || !reason.trim()) return;
    const body = JSON.stringify({ selected_transaction_ids: [...ids].sort((a, b) => a - b), reason: reason.trim() });
    if (pending.current?.body !== body) {
      const key = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte =>
        byte.toString(16).padStart(2, '0'),
      ).join('');
      pending.current = { body, key };
    }
    setSubmitting(true);
    setSubmitError('');
    setAccepted('');
    try {
      const run = await api<Run>(REQUESTS, {
        method: 'POST',
        headers: { 'Idempotency-Key': pending.current.key },
        body,
      });
      setRuns(current => [run, ...current.filter(item => item.key !== run.key)]);
      setAccepted(`재학습 요청을 접수했습니다. 실행 ID ${run.dag_run_id}`);
      setIds([]);
      setReason('');
      pending.current = null;
    } catch (error) {
      const messages: Record<number, string> = {
        422: '확정 상태가 바뀐 거래가 있는지 확인한 후 다시 선택해 주세요.',
        503: 'Airflow 연결 설정과 재학습 DAG 활성화 상태를 확인해 주세요.',
      };
      setSubmitError(error instanceof ApiError ? (messages[error.status] ?? error.message) : (error as Error).message);
    } finally {
      setSubmitting(false);
    }
  }

  async function showResult(key: string) {
    setDetailError('');
    setDetail(undefined);
    try {
      setDetail(await api<Run>(`${REQUESTS}/${key}`));
    } catch (error) {
      setDetailError((error as Error).message);
    }
  }

  const selection = demo ? undefined : { ids, toggle: submitting ? () => {} : toggle };
  return (
    <div className="o-review">
      <div>
        {children(selection)}
        <section className="o-card o-runs">
          <h2>재학습 실행 이력</h2>
          {historyError && (
            <p className="error" role="alert">
              {historyError}
            </p>
          )}
          {demo || !runs.length ? (
            <p className="o-muted">
              {demo ? '관리자 로그인 후 실제 실행을 확인할 수 있습니다.' : '조회된 재학습 요청이 없습니다.'}
            </p>
          ) : (
            <div className="o-table">
              <table>
                <thead>
                  <tr>
                    <th>요청 ID · Run ID</th>
                    <th>요청 시각</th>
                    <th>요청 사유</th>
                    <th>상태</th>
                    <th>결과</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map(run => (
                    <tr key={run.key}>
                      <td>
                        {run.request_id}
                        <br />
                        <code>{run.dag_run_id}</code>
                      </td>
                      <td>{dateTime(run.as_of_time)}</td>
                      <td>{run.reason}</td>
                      <td>
                        {STATUS[detail?.key === run.key ? (detail.result?.state ?? run.state) : run.state] ?? run.state}
                      </td>
                      <td>
                        {['success', 'failed'].includes(run.state) && (
                          <button className="secondary" onClick={() => void showResult(run.key)}>
                            결과 보기
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {detailError && (
            <p className="error" role="alert">
              {detailError}
            </p>
          )}
          {detail && (
            <div className="notice" role="status">
              <p>
                <b>{detail.dag_run_id}</b> · {STATUS[detail.result?.state ?? detail.state] ?? detail.state}
              </p>
              <p>
                {detail.result?.reason
                  ? (REASON[detail.result.reason] ?? detail.result.reason)
                  : 'Airflow에서 확인 가능한 상세 결과가 없습니다.'}
              </p>
              {detail.result?.missing && (
                <p>
                  부족한 거래 · 신규 확정 {detail.result.missing.new_confirmed ?? '—'}건 · 학습셋 확정 사기{' '}
                  {detail.result.missing.train_fraud ?? '—'}건
                </p>
              )}
              {detail.result?.recommended_candidate && <p>추천 후보 · {detail.result.recommended_candidate}</p>}
            </div>
          )}
          {detail?.result?.comparison && <LiveComparison run={detail} />}
        </section>
      </div>
      <form className="o-card" onSubmit={submit}>
        <div className="o-hd">
          <h2>재학습 요청</h2>
        </div>
        <p className="o-muted">
          {demo ? '관리자 로그인 후 재학습을 요청할 수 있습니다.' : '확정 거래를 선택하고 요청 사유를 입력하세요.'}
        </p>
        <p>선택한 거래 {ids.length} / 100건</p>
        <label className="o-field">
          요청 사유
          <textarea
            rows={3}
            value={reason}
            maxLength={500}
            required
            disabled={demo || submitting}
            onChange={event => setReason(event.target.value)}
          />
        </label>
        <button className="primary full" disabled={demo || submitting || !ids.length || !reason.trim()}>
          {submitting ? '요청 중…' : '재학습 요청'}
        </button>
        {accepted && <p role="status">{accepted}</p>}
        {submitError && (
          <p className="error" role="alert">
            {submitError}
          </p>
        )}
      </form>
    </div>
  );
}
