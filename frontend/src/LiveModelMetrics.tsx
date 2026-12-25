import { useEffect, useState } from 'react';
import { dateTime } from './api';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
type Matrix = { tn: number; fp: number; fn: number; tp: number };
type ScorePolicy = { policy_version?: string; signal?: number; auth?: number; block?: number; source?: string };
type Counts = {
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
type Comparison = {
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
export type CurrentModel = {
  model_name: string;
  registry_version: string | null;
  serving: {
    instance: string;
    version: string;
    algorithm: string | null;
    feature_count: number;
    trained_at: string | null;
    validation_ap: number | null;
    validation_period: string | null;
  } | null;
};
export const RETRAINING_REQUESTS = '/admin/retraining/requests';

export function useCurrentModel(api: Api, enabled: boolean) {
  const [model, setModel] = useState<CurrentModel>();
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
        const current = await api<CurrentModel>('/admin/models/current', { signal });
        if (!controller.signal.aborted) setModel(current);
      } catch {
        if (!controller.signal.aborted) setModel(undefined);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 30000);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, enabled]);
  return enabled ? model : undefined;
}

export function useLatestComparison(api: Api, enabled: boolean) {
  const [state, setState] = useState<{ run?: RetrainingRun; message: string }>({ message: '비교 결과 조회 중…' });
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      const init = { signal: AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]) };
      try {
        const { items } = await api<{ items: RetrainingRun[] }>(RETRAINING_REQUESTS, init);
        const completed = items.filter(run => run.state === 'success');
        let hadError = false;
        for (let index = 0; index < completed.length; index += 4) {
          const batch = await Promise.allSettled(
            completed.slice(index, index + 4).map(run => api<RetrainingRun>(`${RETRAINING_REQUESTS}/${run.key}`, init)),
          );
          if (controller.signal.aborted) return;
          hadError ||= batch.some(item => item.status === 'rejected');
          const match = batch.find(item => item.status === 'fulfilled' && item.value.result?.comparison?.reference);
          if (match?.status === 'fulfilled') {
            setState({ run: match.value, message: '' });
            return;
          }
        }
        if (!controller.signal.aborted)
          setState({
            message: hadError ? '일부 재학습 결과를 조회하지 못했습니다.' : '최근 요청에 완료된 비교 결과가 없습니다.',
          });
      } catch {
        if (!controller.signal.aborted) setState({ message: '재학습 비교 결과를 조회할 수 없습니다.' });
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, 30000);
      }
    }
    setState({ message: '비교 결과 조회 중…' });
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [api, enabled]);
  return enabled ? state : { message: '샘플 모드 · 고정 백테스트' };
}

const name = (algorithm?: string | null) =>
  algorithm === 'lightgbm' ? 'LightGBM' : algorithm === 'xgboost' ? 'XGBoost' : algorithm || '미확인';
const number = (value?: number | null) => (value == null ? '미확인' : value.toLocaleString('ko-KR'));
const ap = (value?: number | null) => (value == null ? '미확인' : value.toFixed(3));
const percent = (value?: number) => (value == null ? '미확인' : `${(value * 100).toFixed(1)}%`);
function amount(value?: string | null) {
  if (value == null) return '미확인';
  const [integer, fraction] = value.split('.');
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
}

export function LiveComparison({
  run,
  view = 'overview',
}: {
  run: RetrainingRun;
  view?: 'overview' | 'evidence' | 'cost';
}) {
  const result = run.result;
  const comparison = result?.comparison;
  const [threshold, setThreshold] = useState<'auth' | 'block'>('block');
  if (!comparison?.reference) return null;
  const context = result?.comparison_context;
  const policy = result?.score_policy ?? comparison.score_policy;
  const auth = policy?.auth;
  const block = policy?.block;
  const authLabel = auth == null ? '인증 기준' : `${auth}점`;
  const blockLabel = block == null ? '차단 기준' : `${block}점`;
  const entries = Object.entries(comparison.candidates ?? {});
  const models = [
    {
      id: 'reference',
      label: `기준 모델${comparison.reference_version ? ` v${comparison.reference_version}` : ''}`,
      counts: comparison.reference,
      evaluationAp: comparison.reference.metrics?.pr_auc,
      selectionAp: undefined,
    },
    ...entries.map(([id, candidate]) => ({
      id,
      label: name(id),
      counts: candidate.policy_counts,
      evaluationAp: candidate.pr_auc,
      selectionAp: candidate.selection_ap,
    })),
    ...(entries.length === 0 && comparison.candidate
      ? [
          {
            id: 'candidate',
            label: '후보 모델',
            counts: comparison.candidate,
            evaluationAp: comparison.candidate.metrics?.pr_auc,
            selectionAp: undefined,
          },
        ]
      : []),
  ];
  const rows: [string, (model: (typeof models)[number]) => string][] = [
    ['평가 AP', model => ap(model.evaluationAp)],
    ['선택 구간 AP', model => (model.id === 'reference' ? '—' : ap(model.selectionAp))],
    [`${authLabel} 미만 미탐 사기 건수`, model => number(model.counts.fraud_below_auth ?? model.counts.fraud_below_71)],
    [
      `${authLabel} 미만 미탐 사기 금액 (평가 데이터 단위)`,
      model => amount(model.counts.fraud_below_auth_amount ?? model.counts.fraud_below_71_amount),
    ],
    [`${blockLabel} 이상 정상 차단`, model => number(model.counts.normal_blocked)],
    [
      auth != null && block != null ? `${auth}~${block - 1}점 추가 인증` : '인증 기준 이상·차단 기준 미만 추가 인증',
      model => number(model.counts.pass_requests),
    ],
  ];
  return (
    <section className="o-card">
      <div className="o-hd">
        <h2>{view === 'cost' ? '평가 거래 성능·비용 입력' : '재학습 실행 비교'}</h2>
        <span className="o-tag live">연결됨</span>
      </div>
      <p className="o-source">
        Airflow Run <code>{run.dag_run_id}</code> · 평가 {number(comparison.evaluation_rows)}건 · 확정 사기{' '}
        {number(comparison.evaluation_fraud)}건
      </p>
      <p className="o-source">
        실행 기준 · 인증 {auth == null ? '미확인' : `${auth}점`} · 차단 {block == null ? '미확인' : `${block}점`}
        {policy?.policy_version ? ` · 정책 ${policy.policy_version}` : ''}
      </p>
      {context && (
        <p className="o-source">
          평가 구간(한국시간) {dateTime(context.evaluation_start)}부터 {dateTime(context.evaluation_end)} 직전까지
        </p>
      )}
      <div className="o-table">
        <table>
          <thead>
            <tr>
              <th scope="col">지표</th>
              {models.map(model => (
                <th scope="col" key={model.id}>
                  {model.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, read]) => (
              <tr key={label}>
                <th scope="row">{label}</th>
                {models.map(model => (
                  <td key={model.id}>{read(model)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {view === 'cost' && (
        <p className="o-muted">
          미탐 금액은 평가 데이터 단위를 따릅니다. 환율·건당 비용 기준 확정 후 예상 비용을 산출할 수 있습니다.
        </p>
      )}
      {view === 'overview' && (
        <>
          <h3>평가 AP 비교</h3>
          <div className="o-bars">
            {models.map(model => (
              <div key={model.id} className="o-bar-row">
                <span>{model.label}</span>
                <i className="r" style={{ width: `${Math.max(0, Math.min(1, model.evaluationAp ?? 0)) * 100}%` }} />
                <b>{ap(model.evaluationAp)}</b>
              </div>
            ))}
          </div>
        </>
      )}
      <div className="o-hd">
        <h3>혼동행렬</h3>
        <label>
          판정 기준{' '}
          <select value={threshold} onChange={event => setThreshold(event.target.value === 'auth' ? 'auth' : 'block')}>
            <option value="block">{blockLabel} 이상 · 차단</option>
            <option value="auth">{authLabel} 이상 · 인증 또는 차단</option>
          </select>
        </label>
      </div>
      <div className="o-table">
        <table>
          <thead>
            <tr>
              <th scope="col">모델</th>
              <th scope="col">TN</th>
              <th scope="col">FP</th>
              <th scope="col">FN</th>
              <th scope="col">TP</th>
              <th scope="col">재현율</th>
              <th scope="col">정밀도</th>
            </tr>
          </thead>
          <tbody>
            {models.map(model => {
              const matrices = model.counts.confusion_matrices;
              const matrix =
                threshold === 'auth' ? (matrices?.at_auth ?? matrices?.at_71) : (matrices?.at_block ?? matrices?.at_81);
              const actualPositive = matrix ? matrix.tp + matrix.fn : 0;
              const predictedPositive = matrix ? matrix.tp + matrix.fp : 0;
              return (
                <tr key={model.id}>
                  <th scope="row">{model.label}</th>
                  <td>{number(matrix?.tn)}</td>
                  <td>{number(matrix?.fp)}</td>
                  <td>{number(matrix?.fn)}</td>
                  <td>{number(matrix?.tp)}</td>
                  <td>{percent(matrix && actualPositive ? matrix.tp / actualPositive : undefined)}</td>
                  <td>{percent(matrix && predictedPositive ? matrix.tp / predictedPositive : undefined)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h3>선정 근거</h3>
      <p>
        {comparison.selected
          ? `추천 후보 · ${name(comparison.selected)}`
          : comparison.decision === 'keep_champion'
            ? '기준 모델 유지'
            : comparison.reason || '추천 후보 미확인'}
      </p>
      {entries.map(([id, candidate]) =>
        candidate.checks?.length ? (
          <div key={id}>
            <b>{name(id)}</b>
            <ul>
              {candidate.checks.map(check => (
                <li key={check.name}>
                  {check.name} · {check.passed ? '통과' : '미달'} ({check.actual})
                </li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
    </section>
  );
}
