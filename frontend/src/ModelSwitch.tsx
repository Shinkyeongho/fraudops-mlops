/**
 * 승격 승인·이전 버전 복구 (확인 창 + 전환·복구 이력) / Promotion approval and rollback
 * - 화면: 비교표 아래 버튼 → 확인 창(담당자 자동, 사유 필수, 승격은 복구 방법 확인 체크) → 이력.
 * - 연결: 백엔드 GET·POST /admin/models/transitions (장기욱 ded9d21). 담당자는 서버가 로그인 세션으로 기록한다.
 *   승격 대상은 Registry @challenger 숫자 버전. /admin/models/current에 challenger_version이 오면 자동으로 채운다.
 * - 샘플 모드나 전환 작업자가 꺼진 환경: 버튼·확인 창은 그대로 보이고 요청 버튼만 꺼진다. 이력은 예시로 보인다.
 * Same UI in every mode; only the submit button depends on the transition worker being enabled.
 */
import { useEffect, useRef, useState } from 'react';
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
  operating_version_changed_or_unready: '운영 버전이 바뀌었거나 배포 상태를 확인할 수 없음',
  candidate_not_verified: 'Registry @challenger와 요청 버전이 다르거나 후보 검증 전',
  no_previous_version: '복구할 이전 버전 없음',
  rollout_timeout: '새 모델 서빙 준비 시간 초과',
  transition_failed: '전환 중 오류',
  deployment_version_changed: '배포 대상 버전이 바뀜',
  deployment_not_configured: '서빙 배포에 전환 설정 없음',
  registry_version_changed: 'Registry champion이 바뀜',
  registry_update_unconfirmed: 'Registry champion 갱신 확인 불가',
};
const SAMPLE: [string, string, string, string, string][] = [
  ['2026-12-15 10:20', '전환', 'v1 → v2 (LightGBM 후보)', 'fraudops', '드리프트로 재현율 하락, 후보 AP 개선'],
  ['2026-12-16 15:05', '복구', 'v2 → v1', 'fraudops', '오탐 늘어 원래 모델로 되돌림'],
  ['2026-12-11 14:02', '첫 배포', 'v1', 'fraudops', '첫 배포'],
];
const who = (name: string) => (
  <span className="o-who-chip">
    <i>{name.slice(0, 1).toUpperCase()}</i>
    {name}
  </span>
);
const newKey = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');

/** 전환 이력 5초 주기 조회 / Poll transition history every 5s */
function useTransitions(api: Api, live: boolean) {
  const [state, setState] = useState<{ enabled: boolean; items: Transition[]; error: string }>({
    enabled: false,
    items: [],
    error: '',
  });
  useEffect(() => {
    if (!live) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const r = await api<{ enabled: boolean; items: Transition[] }>(PATH, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]),
        });
        if (!controller.signal.aborted) setState({ enabled: r.enabled, items: r.items, error: '' });
      } catch {
        if (!controller.signal.aborted) setState(s => ({ ...s, error: '전환 이력을 조회할 수 없습니다.' }));
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 5000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, live]);
  return [state, setState] as const;
}

/** 비교표 안에 넣을 버튼·확인 창(controls)과 따로 놓을 이력 카드(history)를 함께 돌려줌 / Returns controls (inside the comparison card) and the history card */
export function useModelSwitch({
  api,
  demo,
  username,
  model,
  pick,
  pass,
}: {
  api: Api;
  demo: boolean;
  username: string;
  model?: CurrentModel & { challenger_version?: string | null };
  pick: string;
  pass: string;
}) {
  const [{ enabled, items, error: loadError }, setHistory] = useTransitions(api, !demo);
  const [open, setOpen] = useState<false | Action>(false),
    [reason, setReason] = useState(''),
    [checked, setChecked] = useState(false);
  const [target, setTarget] = useState(''),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [done, setDone] = useState('');
  const pending = useRef<{ body: string; key: string } | undefined>(undefined);
  const challenger = model?.challenger_version ?? '';
  useEffect(() => {
    if (challenger) setTarget(challenger);
  }, [challenger]);

  const current = model?.registry_version ?? null;
  const lastApplied = items.find(i => i.state === 'applied');
  const rollbackTo = lastApplied?.target_version === current ? (lastApplied?.previous_version ?? null) : null;
  const inFlight = items.some(i => ['queued', 'running', 'restoring'].includes(i.state));
  // 요청 버튼이 꺼진 이유 (하나만, 가장 먼저 막히는 것) / First reason the submit button is off
  const blocked = demo
    ? '샘플 모드라 요청을 보내지 않습니다.'
    : !enabled
      ? '전환 작업자가 꺼진 환경입니다 (백엔드 FRAUDOPS_MODEL_ROLLOUT_ENABLED=1이면 켜짐).'
      : loadError
        ? loadError
        : !current
          ? '운영 모델 버전을 확인할 수 없습니다.'
          : model?.serving?.version !== current
            ? `Registry champion(v${current})과 실제 서빙 버전이 달라 요청할 수 없습니다.`
            : inFlight
              ? '처리 중인 전환 요청이 있습니다.'
              : open === 'rollback' && !rollbackTo
                ? '이력에 복구할 이전 버전이 없습니다 (승격 적용 뒤에 쓰는 버튼).'
                : '';
  const missing = !reason.trim()
    ? '사유를 입력해 주세요.'
    : open === 'promote' && !/^[1-9][0-9]{0,19}$/.test(target)
      ? '후보 Registry 버전(숫자)을 확인해 주세요.'
      : open === 'promote' && target === current
        ? '운영 중인 버전과 같은 버전입니다.'
        : open === 'promote' && !checked
          ? '복구 방법 확인에 체크해 주세요.'
          : '';

  async function submit() {
    if (!open || blocked || missing || busy) return;
    const body = JSON.stringify({
      action: open,
      reason: reason.trim(),
      expected_version: current,
      ...(open === 'promote' ? { target_version: target } : {}),
    });
    if (pending.current?.body !== body) pending.current = { body, key: newKey() };
    setBusy(true);
    setError('');
    try {
      const r = await api<Transition>(PATH, {
        method: 'POST',
        headers: { 'Idempotency-Key': pending.current.key },
        body,
      });
      setHistory(s => ({ ...s, items: s.items.some(i => i.id === r.id) ? s.items : [r, ...s.items] }));
      pending.current = undefined;
      setDone(open === 'promote' ? `v${target} 승격 요청을 접수했습니다.` : `v${rollbackTo} 복구 요청을 접수했습니다.`);
      setOpen(false);
      setReason('');
      setChecked(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const liveHistory = !demo && enabled;
  const controls = (
    <>
      <div className="o-actions">
        <span className="o-pass">{pass}</span>
        <button
          className="secondary"
          onClick={() => {
            setOpen('promote');
            setDone('');
          }}
        >
          {pick} 승격 승인 요청
        </button>
        <button
          className="secondary"
          onClick={() => {
            setOpen('rollback');
            setDone('');
          }}
        >
          이전 버전으로 복구
        </button>
        {liveHistory ? (
          <span className="o-tag live" title="승격·복구 요청 API">
            연결됨
          </span>
        ) : (
          <span className="o-tag backend" title={blocked}>
            미연동
          </span>
        )}
      </div>
      {done && (
        <p className="o-note" role="status">
          {done} 처리 상태는 아래 이력에서 확인할 수 있습니다.
        </p>
      )}
      {open && (
        <div
          className="o-modal"
          role="dialog"
          aria-label={open === 'rollback' ? '이전 버전 복구 확인' : '승격 승인 확인'}
        >
          {open === 'rollback' ? (
            <>
              <b>이전 운영 버전으로 복구할까요?</b>
              <p className="o-muted">
                복구 대상: {rollbackTo ? `v${rollbackTo} (직전 운영 버전)` : '직전 운영 버전'} · 지금 운영{' '}
                {current ? `v${current}` : '버전 미확인'} · 복구도 같은 자동 파이프라인(Registry champion 변경 → K8s
                재배포)이 처리합니다. 담당자 판단으로 바로 요청할 수 있고, 사유가 이력에 남습니다.
              </p>
            </>
          ) : (
            <>
              <b>{pick} 후보 승격을 승인할까요?</b>
              <p className="o-muted">
                {pass} · 승인하면 자동 파이프라인(Registry champion 변경 → K8s 재배포 → 서빙 버전 확인)이 교체합니다.
                사람이 직접 모델 파일을 바꾸지 않습니다. 실패하면 이전 버전으로 자동 복원됩니다.
              </p>
            </>
          )}
          <label className="o-field">
            담당자
            <input value={`${username} (로그인한 관리자, 자동)`} readOnly />
          </label>
          {open === 'promote' && (
            <label className="o-field">
              후보 Registry 버전 (@challenger){challenger ? ' · 자동' : ''}
              <input
                inputMode="numeric"
                value={target}
                readOnly={!!challenger}
                onChange={e => setTarget(e.target.value.trim())}
                placeholder="예: 2 · Registry @challenger 숫자 버전"
              />
            </label>
          )}
          <label className="o-field">
            {open === 'rollback' ? '복구 사유 (필수)' : '승인 사유 (필수)'}
            <textarea
              rows={2}
              maxLength={500}
              value={reason}
              onChange={e => setReason(e.target.value)}
              placeholder={
                open === 'rollback'
                  ? '예: 배포 뒤 오탐(막힌 정상 결제)이 늘어 직전 버전으로 되돌림'
                  : '예: 교체 조건 5개 통과, 81점 재현율 개선'
              }
            />
          </label>
          {open === 'promote' && (
            <label className="o-check">
              <input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />
              되돌리기(복구) 방법을 확인했습니다
            </label>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="o-actions">
            <span className="o-muted" style={{ marginRight: 'auto' }}>
              {blocked || missing || '승인·복구 모두 담당자·사유·시각이 이력에 남습니다.'}
            </span>
            <button
              className="secondary"
              onClick={() => {
                setOpen(false);
                setError('');
              }}
            >
              취소
            </button>
            <button
              className="primary"
              disabled={!!blocked || !!missing || busy}
              title={blocked || missing || undefined}
              onClick={submit}
            >
              {busy ? '요청 중…' : open === 'rollback' ? '복구 요청' : '승인'}
            </button>
          </div>
        </div>
      )}
    </>
  );
  const history = (
    <section className="o-card">
      <div className="o-hd">
        <h2>전환 · 복구 이력</h2>
        {liveHistory ? (
          <span className="o-tag live">연결됨</span>
        ) : (
          <span>
            <span className="o-tag example">예시</span>{' '}
            <span className="o-tag backend" title={blocked}>
              미연동
            </span>
          </span>
        )}
      </div>
      {liveHistory ? (
        items.length ? (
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
                {items.map(i => (
                  <tr key={i.id}>
                    <td>{dateTime(i.requested_at)}</td>
                    <td>{i.finished_at ? dateTime(i.finished_at) : '—'}</td>
                    <td>
                      <span className={'o-pill ' + (i.action === 'rollback' ? 'back' : 'ok')}>
                        {i.action === 'rollback' ? '복구' : '승격'}
                      </span>
                    </td>
                    <td>
                      v{i.previous_version ?? i.expected_version} →{' '}
                      {(i.target_version ?? i.requested_version)
                        ? `v${i.target_version ?? i.requested_version}`
                        : '직전 버전'}
                    </td>
                    <td>{who(i.requested_by)}</td>
                    <td>{i.reason}</td>
                    <td>
                      {STATE[i.state] ?? i.state}
                      {i.error && (
                        <>
                          <br />
                          <small className="o-muted">{ERRORS[i.error] ?? i.error}</small>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="o-empty">
            아직 승격·복구 요청이 없습니다. 요청하면 담당자·사유·시각·처리 상태가 여기에 남습니다.
          </div>
        )
      ) : (
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>시각</th>
                <th>구분</th>
                <th>버전</th>
                <th>담당자</th>
                <th>사유</th>
              </tr>
            </thead>
            <tbody>
              {SAMPLE.map(h => (
                <tr key={h[0]}>
                  <td>{h[0]}</td>
                  <td>
                    <span className={'o-pill ' + (h[1] === '복구' ? 'back' : 'ok')}>{h[1]}</span>
                  </td>
                  <td>{h[2]}</td>
                  <td>{who(h[3])}</td>
                  <td>{h[4]}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="o-source">
        출처 · {liveHistory ? '모델 전환 이력 API · 담당자는 서버가 로그인 세션으로 기록' : `예시 이력 · ${blocked}`}
      </p>
    </section>
  );
  return { controls, history };
}
