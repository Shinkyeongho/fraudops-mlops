import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { ApiError, type Api } from '../../api/client';
import { useIdempotencyKey } from '../../api/idempotency';
import { startPolling } from '../../api/polling';
import { CardHeader } from '../../shared/headings';
import { MAX_SELECTED, type ReviewSelection } from '../transactions/TransactionTable';
import { RunHistory } from './RunHistory';
import { RETRAINING_REQUESTS, type RetrainingRun } from './runs';

const SUBMIT_ERRORS: Record<number, string> = {
  422: '확정 상태가 바뀐 거래가 있는지 확인한 후 다시 선택해 주세요.',
  503: 'Airflow 연결 설정과 재학습 DAG 활성화 상태를 확인해 주세요.',
};

/**
 * 재학습 검토: 거래를 고르고, 요청하고, 실행 이력을 본다 / Pick transactions, request retraining, see run history
 * 거래 목록은 children으로 받는다. 이 화면은 무엇을 골랐는지만 안다.
 */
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
  const [submitting, setSubmitting] = useState(false);
  const { runs, addRun, error } = useRetrainingRuns(api, demo);

  function toggle(id: number) {
    setIds(current =>
      current.includes(id)
        ? current.filter(selected => selected !== id)
        : current.length < MAX_SELECTED
          ? [...current, id]
          : current,
    );
  }
  const selection = demo ? undefined : { ids, toggle: submitting ? () => {} : toggle };
  return (
    <div className="o-review">
      <div>
        {children(selection)}
        <RunHistory api={api} demo={demo} runs={runs} error={error} />
      </div>
      <RequestForm
        api={api}
        demo={demo}
        ids={ids}
        submitting={submitting}
        setSubmitting={setSubmitting}
        onAccepted={run => {
          addRun(run);
          setIds([]);
        }}
      />
    </div>
  );
}

/** 재학습 요청 목록을 10초마다 다시 읽는다 / Poll the request list every 10 s */
function useRetrainingRuns(api: Api, demo: boolean) {
  const [runs, setRuns] = useState<RetrainingRun[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    if (demo) return;
    return startPolling(async signal => {
      try {
        const page = await api<{ items: RetrainingRun[] }>(RETRAINING_REQUESTS);
        if (signal.aborted) return;
        setRuns(page.items);
        setError('');
      } catch (e) {
        if (!signal.aborted) setError((e as Error).message);
      }
    }, 10000);
  }, [api, demo]);
  const addRun = (run: RetrainingRun) => setRuns(current => [run, ...current.filter(item => item.key !== run.key)]);
  return { runs, addRun, error };
}

function RequestForm({
  api,
  demo,
  ids,
  submitting,
  setSubmitting,
  onAccepted,
}: {
  api: Api;
  demo: boolean;
  ids: number[];
  submitting: boolean;
  setSubmitting: (value: boolean) => void;
  onAccepted: (run: RetrainingRun) => void;
}) {
  const [reason, setReason] = useState('');
  const [error, setError] = useState('');
  const [accepted, setAccepted] = useState('');
  const idempotency = useIdempotencyKey();
  const blocked = demo || submitting || !ids.length || !reason.trim();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (blocked) return;
    const body = JSON.stringify({ selected_transaction_ids: [...ids].sort((a, b) => a - b), reason: reason.trim() });
    setSubmitting(true);
    setError('');
    setAccepted('');
    try {
      const run = await api<RetrainingRun>(RETRAINING_REQUESTS, {
        method: 'POST',
        headers: idempotency.headers(body),
        body,
      });
      onAccepted(run);
      setAccepted(`재학습 요청을 접수했습니다. 실행 ID ${run.dag_run_id}`);
      setReason('');
      idempotency.clear();
    } catch (e) {
      const text = e instanceof ApiError && SUBMIT_ERRORS[e.status];
      setError(text || (e as Error).message);
    } finally {
      setSubmitting(false);
    }
  }
  return (
    <form className="o-card" onSubmit={submit}>
      <CardHeader title="재학습 요청" />
      <p className="o-muted">
        {demo ? '관리자 로그인 후 재학습을 요청할 수 있습니다.' : '확정 거래를 선택하고 요청 사유를 입력하세요.'}
      </p>
      <p>
        선택한 거래 {ids.length} / {MAX_SELECTED}건
      </p>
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
      <button className="primary full" disabled={blocked}>
        {submitting ? '요청 중…' : '재학습 요청'}
      </button>
      {accepted && <p role="status">{accepted}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}
