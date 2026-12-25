import { useEffect, useRef, useState, type FormEvent } from 'react';
import { dateTime } from './api';
import type { CurrentModel } from './LiveModelMetrics';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
type Action = 'promote' | 'rollback';
type Transition = {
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
const PATH = '/admin/models/transitions';
const STATE: Record<string, string> = {
  queued: '대기',
  running: '적용 중',
  restoring: '이전 버전 복원 중',
  applied: '적용 완료',
  failed: '실패 · 이전 버전 복원 완료',
  rejected: '요청 거절',
};
const ERRORS: Record<string, string> = {
  operating_version_changed_or_unready: '현재 운영 버전이 바뀌었거나 배포 상태를 확인할 수 없습니다.',
  candidate_not_verified: '현재 Registry challenger와 후보 검증 상태를 확인해 주세요.',
  no_previous_version: '이력에서 복구할 버전을 찾을 수 없습니다.',
  rollout_timeout: '새 모델의 서빙 준비 시간이 초과되었습니다.',
  transition_failed: '모델 전환 중 오류가 발생했습니다.',
  deployment_version_changed: '배포 대상 버전이 변경되었습니다.',
  deployment_not_configured: '서빙 배포에 모델 전환 설정이 적용되지 않았습니다.',
  registry_version_changed: 'Registry champion이 변경되었습니다.',
  registry_update_unconfirmed: 'Registry champion 갱신을 확인할 수 없습니다.',
};

export function ModelTransitions({ api, demo, model }: { api: Api; demo: boolean; model?: CurrentModel }) {
  const [enabled, setEnabled] = useState(false);
  const [items, setItems] = useState<Transition[]>([]);
  const [action, setAction] = useState<Action>('promote');
  const [target, setTarget] = useState('');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [submitError, setSubmitError] = useState('');
  const pending = useRef<{ body: string; key: string } | undefined>(undefined);

  useEffect(() => {
    if (demo) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
      try {
        const response = await api<{ enabled: boolean; items: Transition[] }>(PATH, { signal });
        if (!controller.signal.aborted) {
          setEnabled(response.enabled);
          setItems(response.items);
          setLoadError('');
        }
      } catch {
        if (!controller.signal.aborted) setLoadError('전환 이력을 조회할 수 없습니다.');
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 5000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, demo]);

  const current = model?.registry_version;
  const lastApplied = items.find(item => item.state === 'applied');
  const rollbackTo = lastApplied?.target_version === current ? lastApplied?.previous_version : null;
  const pendingChange = items.some(item => ['queued', 'running', 'restoring'].includes(item.state));
  const available = !demo && enabled && !loadError && current && model?.serving?.version === current && !pendingChange;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!available || busy || !reason.trim() || (action === 'rollback' && !rollbackTo)) return;
    const body = JSON.stringify({
      action,
      reason: reason.trim(),
      expected_version: current,
      ...(action === 'promote' ? { target_version: target } : {}),
    });
    if (pending.current?.body !== body) {
      const key = Array.from(crypto.getRandomValues(new Uint8Array(16)), byte =>
        byte.toString(16).padStart(2, '0'),
      ).join('');
      pending.current = { body, key };
    }
    setBusy(true);
    setSubmitError('');
    try {
      const request = await api<Transition>(PATH, {
        method: 'POST',
        headers: { 'Idempotency-Key': pending.current.key },
        body,
      });
      setItems(items => (items.some(item => item.id === request.id) ? items : [request, ...items]));
      setReason('');
      setTarget('');
      pending.current = undefined;
    } catch (error) {
      setSubmitError((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="o-card">
      <div className="o-hd">
        <h2>전환 · 복구 이력</h2>
        <span className={`o-tag ${enabled ? 'live' : 'backend'}`}>{enabled ? '연결됨' : '비활성'}</span>
      </div>
      {loadError && (
        <p className="error" role="alert">
          {loadError}
        </p>
      )}
      {demo || !enabled ? (
        <p className="o-muted">승격·복구는 전환 작업자가 활성화된 환경에서 요청할 수 있습니다.</p>
      ) : (
        <form onSubmit={submit}>
          <div className="o-actions">
            <label className="o-field">
              작업
              <select
                value={action}
                onChange={event => setAction(event.target.value === 'rollback' ? 'rollback' : 'promote')}
              >
                <option value="promote">승격</option>
                <option value="rollback" disabled={!rollbackTo}>
                  이전 버전 복구
                </option>
              </select>
            </label>
            {action === 'promote' ? (
              <label className="o-field">
                Registry challenger 숫자 버전
                <input
                  inputMode="numeric"
                  pattern="[1-9][0-9]{0,19}"
                  value={target}
                  onChange={event => setTarget(event.target.value)}
                  required
                />
              </label>
            ) : (
              <p>복구 대상 {rollbackTo ? `v${rollbackTo}` : '미확인'}</p>
            )}
          </div>
          <label className="o-field">
            사유
            <textarea maxLength={500} value={reason} onChange={event => setReason(event.target.value)} required />
          </label>
          <p className="o-muted">
            {pendingChange ? '전환 요청을 처리 중입니다.' : `현재 운영 버전 ${current ? `v${current}` : '미확인'}`}
          </p>
          <button className="primary" disabled={!available || busy || (action === 'rollback' && !rollbackTo)}>
            {busy ? '요청 중…' : action === 'promote' ? '승격 요청' : '복구 요청'}
          </button>
          {submitError && (
            <p className="error" role="alert">
              {submitError}
            </p>
          )}
        </form>
      )}
      {enabled &&
        (items.length ? (
          <div className="o-table">
            <table>
              <thead>
                <tr>
                  <th>접수 시각</th>
                  <th>완료 시각</th>
                  <th>구분</th>
                  <th>버전</th>
                  <th>담당자</th>
                  <th>사유</th>
                  <th>상태</th>
                </tr>
              </thead>
              <tbody>
                {items.map(item => (
                  <tr key={item.id}>
                    <td>{dateTime(item.requested_at)}</td>
                    <td>{dateTime(item.finished_at)}</td>
                    <td>{item.action === 'promote' ? '승격' : '복구'}</td>
                    <td>
                      v{item.previous_version ?? item.expected_version} →{' '}
                      {item.target_version || item.requested_version
                        ? `v${item.target_version ?? item.requested_version}`
                        : '—'}
                    </td>
                    <td>{item.requested_by}</td>
                    <td>{item.reason}</td>
                    <td>
                      {STATE[item.state] ?? item.state}
                      {item.error && (
                        <>
                          <br />
                          {ERRORS[item.error] ?? item.error}
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="o-muted">승격·복구 요청 이력이 없습니다.</p>
        ))}
    </section>
  );
}
