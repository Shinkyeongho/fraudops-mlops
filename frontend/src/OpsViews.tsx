/**
 * 통합본 화면 묶음 / Combined console views
 * - 대시보드 위 할 일 배너·ML 단계 상태 줄, 재학습 검토, 모델 관리, 드리프트, 시스템 상태·뉴스줄
 * - 딱지: 연결됨(서버 응답) · 예시(문서 숫자, 출처 표시) · 미연동
 * - 예시 숫자 출처: docs/evaluation/seo-data-model.md (서정길), docs/evaluation/kyeongho-comparison-review.md (신경호)
 *   백엔드 검토 전이므로 화면에서 "예시"로만 보여 줌. Document numbers are shown as examples only.
 */
/// <reference types="vite/client" />
import { stages, metricFor, type Metric, type Stage } from './pipeline';
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ModelEvidence } from './ModelEvidence';
import { ModelCharts } from './ModelCharts';
import { ConfusionCard } from './ModelErrors';
import { evaluation, days, driftBacktest, type Evidence } from './backtestResults';
import { LiveComparison, type CurrentModel, type RetrainingRun } from './LiveModelMetrics';
import { useModelSwitch } from './ModelSwitch';
import { DRIFT_PATH, DriftMonitorCard, driftMetric, useDriftReport } from './DriftMonitor';
import { ArrowRight, RefreshCw } from 'lucide-react';
import type { Alert, Page, Transaction } from './api';

type Api = <T>(path: string, init?: RequestInit) => Promise<T>;
export type TagKind = 'live' | 'example' | 'backend' | 'backtest' | 'sim' | 'assume';
const TAG_TEXT: Record<TagKind, string> = {
  live: '연결됨',
  example: '예시',
  backend: '미연동',
  backtest: '백테스트',
  sim: '시뮬레이션',
  assume: '비용 가정',
};

/** 데이터 출처 딱지 / Data source tag */
export function Tag({ kind, title }: { kind: TagKind; title?: string }) {
  return (
    <span className={'o-tag ' + kind} title={title}>
      {TAG_TEXT[kind]}
    </span>
  );
}

/** 출처 줄 / Source line under an example panel */
function Source({ children }: { children: ReactNode }) {
  return <p className="o-source">출처 · {children}</p>;
}

/** 대시보드 맨 위 할 일 배너 / To-do banner */
export function TodoBanner({ demo, api, alerts }: { demo: boolean; api: Api; alerts: Alert[] }) {
  const [review, setReview] = useState<number | null>(null);
  useEffect(() => {
    if (demo) {
      setReview(null);
      return;
    }
    let on = true;
    api<Page<Transaction>>('/admin/transactions?limit=25&review_only=true')
      .then(r => {
        if (on) setReview(r.items.filter(t => t.label_status !== 'confirmed').length);
      })
      .catch(() => {
        if (on) setReview(null);
      });
    return () => {
      on = false;
    };
  }, [demo, api]);
  const unread = alerts.filter(a => !a.read_at).length;
  const items = [
    { n: unread, text: '확인 안 한 고위험 알림', to: '/admin/alerts', tone: 'red' },
    { n: review, text: '새 패턴 검토 대상 (미확정)', to: '/admin/review', tone: 'purple' },
  ];
  return (
    <div className="o-todo">
      <b>오늘 할 일</b>
      {items.map(i => (
        <Link key={i.to} to={i.to} className={'o-todo-item ' + i.tone}>
          <strong>{i.n === null ? '—' : i.n}</strong>
          {i.text}
          <ArrowRight size={14} />
        </Link>
      ))}
      <Tag kind="live" title="관리자 API 응답 기준" />
    </div>
  );
}

/** ML 단계 상태 줄: 데이터 → 모델 → 기록 → 서빙 → 감시 → 재학습 → 배포 / ML pipeline status strip */
const defaultFeed = '/pipeline.json';
const feed = import.meta.env.VITE_PIPELINE_URL?.trim() || defaultFeed;
const seconds = Number(import.meta.env.VITE_PIPELINE_REFRESH_SECONDS);
const interval = Number.isInteger(seconds) && seconds >= 5 && seconds <= 3600 ? seconds : 30;

export function PipelineStrip({ status, demo, api }: { status: SystemStatus; demo: boolean; api: Api }) {
  const drift = driftMetric(useDriftReport(api, !demo));
  const url = demo ? defaultFeed : feed;
  const [result, setResult] = useState<{ url: string; data: unknown; at: number; failed: boolean }>();
  const [refresh, reload] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function update() {
      try {
        const endpoint = new URL(url, location.origin);
        if (endpoint.origin !== location.origin) throw Error('Invalid feed origin');
        const response = await fetch(endpoint, {
          cache: 'no-store',
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(8000)]),
        });
        if (!response.ok) throw Error('Unavailable');
        const data: unknown = await response.json();
        if (!data || typeof data !== 'object' || Array.isArray(data)) throw Error('Invalid feed');
        if (!controller.signal.aborted) setResult({ url, data, at: Date.now(), failed: false });
      } catch {
        if (!controller.signal.aborted) setResult({ url, data: null, at: Date.now(), failed: true });
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(update, interval * 1000);
      }
    }
    void update();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [url, refresh]);
  const current = result?.url === url ? result : undefined;
  const server = status.checks.find(check => check.key === 'server');
  const connected = server?.state === 'ok' || server?.state === 'warn';
  const serving: Metric = {
    tool: 'FastAPI',
    state: server?.state ?? 'idle',
    source: demo ? '샘플 모드에서 조회하지 않음' : (server?.api ?? '확인 전'),
    kind: demo ? 'example' : connected ? 'live' : 'unknown',
    value: demo ? '샘플 모드' : (server?.value ?? '확인 중'),
    note: demo
      ? '서버 조회 안 함'
      : server?.ms != null
        ? server.ms + 'ms · ' + fmtAgo(status.checkedAt)
        : fmtAgo(status.checkedAt),
  };
  const cards = (Object.keys(stages) as Stage[]).map(id => {
    const item: Metric =
      id === 'serving'
        ? serving
        : id === 'monitor' && drift
          ? drift
          : current?.data
            ? metricFor(id, current.data, !demo && url !== defaultFeed)
            : {
                kind: 'unknown',
                state: 'idle',
                tool: '—',
                value: current ? '조회 실패' : '확인 중',
                note: '',
                source: '조회 전 또는 응답 없음',
              };
    return { ...item, id, name: stages[id] };
  });
  return (
    <section className="o-card o-pipe">
      <div className="o-hd">
        <h2>모델 운영 단계</h2>
        <small>
          {current?.failed
            ? '자료 조회 실패 · 자동 재시도'
            : current
              ? '자료 조회 ' + new Date(current.at).toLocaleTimeString('ko-KR')
              : '자료 조회 중'}{' '}
          · {interval}초 간격
          <button className="pipe-refresh" onClick={() => reload(r => r + 1)}>
            자료 갱신
          </button>
        </small>
      </div>
      <ol>
        {cards.map(s => (
          <li key={s.id} className={s.state}>
            <div className="o-pipe-top">
              <span className="o-dot" />
              <b>{s.name}</b>
              {s.kind === 'pending' || s.kind === 'unknown' ? (
                <span className="o-tag backend">{s.kind === 'pending' ? '미연동' : '미확인'}</span>
              ) : (
                <Tag kind={s.kind} title={s.source} />
              )}
            </div>
            <small>{s.tool}</small>
            <strong>{s.value}</strong>
            <em>{s.note}</em>
          </li>
        ))}
      </ol>
      <details className="o-source">
        <summary>단계별 출처와 근거</summary>
        {cards.map(s => (
          <div key={s.id}>
            <b>{s.name}</b>　{s.source}
          </div>
        ))}
      </details>
    </section>
  );
}

/** 모델 관리 (M04 시안을 앱으로) / Model management */
type ModelViewProps = {
  username: string;
  api: Api;
  demo: boolean;
  model?: CurrentModel;
  run?: RetrainingRun;
  message: string;
};
export function ModelView(p: ModelViewProps) {
  const [params] = useSearchParams();
  const evidence = params.get('view') === 'evidence';
  return (
    <>
      <div className="o-top">
        <div>
          <h1>모델 관리</h1>
          <p className="o-sub">운영 모델과 후보의 성능, 비용, 승인 결과를 비교합니다.</p>
        </div>
      </div>
      <div className="evidence-tabs" role="group" aria-label="모델 관리 화면">
        <Link to="/admin/models" aria-current={!evidence ? 'page' : undefined}>
          운영 현황
        </Link>
        <Link to="?view=evidence" aria-current={evidence ? 'page' : undefined}>
          선정 근거
        </Link>
      </div>
      {evidence ? (
        <>
          {p.run && <LiveComparison run={p.run} view="evidence" />}
          <ModelEvidence />
        </>
      ) : (
        <ModelOverview {...p} />
      )}
    </>
  );
}

function ModelOverview({ username, api, demo, model, run, message }: ModelViewProps) {
  // [항목, v1, LightGBM 튜닝, XGBoost 튜닝, 낮을수록 좋음] · 시드 평균, 값은 backtestResults.ts의 evaluation
  const [v1m, lgm, xgm] = evaluation.evidence,
    TEST = days(evaluation.test.days);
  const metric = (
    label: string,
    get: (e: Evidence) => number,
    low: boolean,
    f: (v: number) => string,
    short: string,
  ): [string, number, number, number, boolean, (v: number) => string, string] => [
    label,
    get(v1m),
    get(lgm),
    get(xgm),
    low,
    f,
    short,
  ];
  const rows = [
    metric(
      `선택 구간 AP (${days(evaluation.selectionDays)}일차(거래일) · 후보 선정 기준)`,
      e => e.selectionAp ?? NaN,
      false,
      v => v.toFixed(3),
      'AP',
    ),
    metric(
      `테스트 AP (${TEST}일차(거래일))`,
      e => e.ap,
      false,
      v => v.toFixed(3),
      'AP',
    ),
    metric(
      '그냥 통과한 사기 (71점 미만)',
      e => e.missed,
      true,
      v => v.toLocaleString('en-US') + '건',
      '놓친 사기 건수',
    ),
    metric(
      '그냥 통과한 사기 금액',
      e => e.amount,
      true,
      v => '$' + v.toLocaleString('en-US'),
      '놓친 사기 금액',
    ),
    metric(
      '막힌 정상 결제 (81점 이상)',
      e => e.blocked,
      true,
      v => v + '건',
      '정상 차단',
    ),
    metric(
      '본인 확인 요청 (71~80점)',
      e => e.challenges,
      true,
      v => v + '건',
      '추가 인증',
    ),
    metric(
      '81점 이상 재현율',
      e => e.recall,
      false,
      v => v.toFixed(1) + '%',
      '재현율',
    ),
    metric(
      '81점 이상 정밀도',
      e => e.precision,
      false,
      v => v.toFixed(1) + '%',
      '정밀도',
    ),
  ];
  // 각 줄에서 두 후보 중 나은 쪽 · 표 아래 문장도 이 결과로 만듦 (숫자가 바뀌면 문장도 같이 바뀜)
  const winner = ([, , lg, xg, low]: (typeof rows)[number]) =>
    Number.isNaN(lg) || Number.isNaN(xg) || lg === xg
      ? ''
      : (low ? lg < xg : lg > xg)
        ? 'LightGBM 튜닝'
        : 'XGBoost 튜닝';
  const winsOf = (m: string) => [...new Set(rows.filter(r => winner(r) === m).map(r => r[6]))].join('·') || '없음';
  const [pick, setPick] = useState<'LightGBM 튜닝' | 'XGBoost 튜닝'>('LightGBM 튜닝');
  // 교체 조건 통과 문구: 재학습 실행 결과가 있으면 그 실행의 검사 결과, 없으면 고정 백테스트 / Gate text from the live run when available
  const runChecks = run?.result?.comparison?.candidates?.[pick.startsWith('LightGBM') ? 'lightgbm' : 'xgboost']?.checks;
  const pass = runChecks?.length
    ? `교체 조건 ${runChecks.length}가지 중 ${runChecks.filter(c => c.passed).length}가지 통과 (Airflow Run ${run?.dag_run_id})`
    : '교체 조건 5가지 통과 (시드 3개 모두 · 고정 백테스트)';
  const sw = useModelSwitch({ api, demo, username, model, pick, pass });
  const bands = [
    ['0~50', '정상 진행', 'ok'],
    ['51~70', '위험 신호 (진행)', 'sig'],
    ['71~80', '추가 본인 확인 (이메일 6자리)', 'auth'],
    ['81~100', '즉시 차단', 'blk'],
  ];
  return (
    <>
      <div className="o-grid2">
        {!demo ? (
          <CurrentModelCard model={model} />
        ) : (
          <section className="o-card">
            <div className="o-hd">
              <h2>현재 운영 모델</h2>
              <Tag kind="example" />
            </div>
            <dl className="o-dl">
              <dt>이름</dt>
              <dd>fraud-model</dd>
              <dt>버전</dt>
              <dd>v1 · @champion</dd>
              <dt>알고리즘</dt>
              <dd>LightGBM · 피처 470개</dd>
              <dt>학습일</dt>
              <dd>2026-12-11</dd>
              <dt>검증 AP</dt>
              <dd>0.666 (102~130일차(거래일))</dd>
              <dt>전환 담당자</dt>
              <dd>
                <span className="o-who-chip">
                  <i>F</i>fraudops (관리자)
                </span>
              </dd>
              <dt>전환 사유</dt>
              <dd>첫 배포</dd>
            </dl>
            <Source>docs/evaluation/seo-data-model.md 머리 표</Source>
          </section>
        )}
        <section className="o-card">
          <div className="o-hd">
            <h2>점수 정책 · 고정 백테스트 기준</h2>
            <Tag kind="example" title="고정 백테스트 기준 · 현재 운영 정책과 다를 수 있음" />
          </div>
          <ul className="o-bands">
            {bands.map(([r, t, c]) => (
              <li key={r} className={c}>
                <b>{r}</b>
                {t}
              </li>
            ))}
          </ul>
          <p className="o-muted">고정 백테스트에 사용한 기준입니다. 현재 운영 정책은 서버 설정을 확인해 주세요.</p>
        </section>
      </div>
      {run ? (
        <LiveComparison run={run} />
      ) : (
        !demo && <p className="o-note">{message} · 아래는 고정 백테스트 자료입니다.</p>
      )}
      <ModelCharts tag={<Tag kind="example" />} />
      <ConfusionCard />
      <section className="o-card">
        <div className="o-hd">
          <h2>
            후보 모델 비교 · 같은 거래 {TEST}일차(거래일) {evaluation.test.total.toLocaleString('en-US')}건
          </h2>
          <Tag kind="example" />
        </div>
        <div className="o-table">
          <table className="o-cmp">
            <thead>
              <tr>
                <th>항목</th>
                <th>v1 (현재)</th>
                {(['LightGBM 튜닝', 'XGBoost 튜닝'] as const).map(m => (
                  <th key={m} className={pick === m ? 'on' : ''}>
                    <label>
                      <input type="radio" name="cand" checked={pick === m} onChange={() => setPick(m)} />
                      {m}
                    </label>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([k, v1, lg, xg, low, f]) => {
                const win = low ? Math.min(lg, xg) : Math.max(lg, xg);
                return (
                  <tr key={k}>
                    <td>{k}</td>
                    <td>{Number.isNaN(v1) ? '—' : f(v1)}</td>
                    {[
                      [lg, 'LightGBM 튜닝'],
                      [xg, 'XGBoost 튜닝'],
                    ].map(([v, m]) => (
                      <td
                        key={m as string}
                        className={(pick === m ? 'on ' : '') + (v === win && lg !== xg ? 'o-win' : '')}
                      >
                        {f(v as number)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="o-muted">
          굵은 초록 = 두 후보 중 나은 쪽. LightGBM은 {winsOf('LightGBM 튜닝')}에서, XGBoost는 {winsOf('XGBoost 튜닝')}
          에서 조금 앞섭니다. 팀은 선택 구간 AP({lgm.selectionAp?.toFixed(3)} &gt; {xgm.selectionAp?.toFixed(3)})로
          LightGBM을 1순위로 정했습니다. 추론 속도·메모리는 아직 측정 전입니다.
        </p>
        <div className="o-diff">
          <b>확인 중 · 결과가 서로 다름</b>
          <p>
            12/16 Airflow 재학습 검증(같은 평가 거래 {evaluation.test.total.toLocaleString('en-US')}건, 로컬 실행·깃
            반영 전)에서는 LightGBM은 교체 조건 5개를 통과했고, <b>XGBoost는 71점·81점 재현율 조건에 미달</b>했습니다.
            위 표(커밋된 백테스트 문서)에서는 둘 다 통과라서, ML 쪽 확인이 끝나면 이 표를 맞춥니다. 적용 검토 대상은
            양쪽 모두 LightGBM입니다.
          </p>
        </div>
        {sw.controls}
        <Source>docs/evaluation/02-retrain-model-evidence.md · 02-retrain-seed-results.md (시드 3개 평균)</Source>
      </section>
      {sw.history}
    </>
  );
}

/** 운영 모델 카드: Registry champion과 실제 서빙 버전을 따로 표시 / Current model: registry champion vs serving version */
function CurrentModelCard({ model }: { model?: CurrentModel }) {
  const serving = model?.serving;
  const mismatch = !!(model?.registry_version && serving && serving.version !== model.registry_version);
  return (
    <section className="o-card">
      <div className="o-hd">
        <h2>현재 운영 모델</h2>
        <Tag kind={serving || model?.registry_version ? 'live' : 'backend'} title="관리자 모델 조회 API" />
      </div>
      <dl className="o-dl">
        <dt>Registry 모델</dt>
        <dd>{model?.model_name ?? '미확인'}</dd>
        <dt>Registry champion</dt>
        <dd>{model?.registry_version ? `v${model.registry_version}` : '미확인'}</dd>
        <dt>실제 서빙 버전</dt>
        <dd>
          {serving ? `v${serving.version}` : '미확인'}
          {mismatch && <b className="o-warn-text"> · champion과 다름</b>}
        </dd>
        <dt>응답 인스턴스</dt>
        <dd>{serving?.instance ?? '미확인'}</dd>
        <dt>알고리즘 · 피처</dt>
        <dd>{serving ? `${serving.algorithm ?? '미확인'} · ${serving.feature_count}개` : '미확인'}</dd>
        <dt>학습일</dt>
        <dd>{serving?.trained_at ? serving.trained_at.slice(0, 10) : '미확인'}</dd>
        <dt>검증 AP</dt>
        <dd>
          {serving?.validation_ap == null
            ? '미확인'
            : `${serving.validation_ap.toFixed(3)}${serving.validation_period ? ` (${serving.validation_period}일차(거래일))` : ''}`}
        </dd>
      </dl>
      <Source>관리자 모델 조회 API · 서빙 정보는 이 요청에 응답한 인스턴스 기준</Source>
    </section>
  );
}

/** 드리프트 (재현율 하락) / Drift view */
export function DriftView({ demo, api }: { demo: boolean; api: Api }) {
  const drift = useDriftReport(api, !demo);
  const periods = [
    { name: 'valid', days: '102~130일차(거래일)', recall: 46.9, precision: 89.8 },
    { name: 'sim', days: '131~161일차(거래일)', recall: 35.1, precision: 81.8 },
    { name: 'final', days: '162~182일차(거래일)', recall: 36.9, precision: 82.7 },
  ];
  const split = [
    ['train', '1~101', '356,216', '3.38%', '학습'],
    ['valid', '102~130', '88,957', '4.04%', '모델 선택'],
    ['sim', '131~161', '86,636', '3.26%', '운영 시뮬레이션'],
    ['final', '162~182', '58,731', '3.76%', '최종 테스트'],
  ];
  return (
    <>
      <div className="o-top">
        <div>
          <h1>드리프트</h1>
          <p className="o-sub">시간이 지나며 모델이 잡는 사기가 줄어드는지 봅니다. 줄어들면 재학습 근거가 됩니다.</p>
        </div>
      </div>
      <DriftMonitorCard demo={demo} state={drift} />
      <section className="o-card">
        <div className="o-hd">
          <h2>81점 기준 재현율 · 정밀도 (v1)</h2>
          <Tag kind="example" />
        </div>
        <div className="o-bars">
          {periods.map(p => (
            <div key={p.name} className="o-bar">
              <small>
                {p.name} · {p.days}
              </small>
              <div className="o-bar-row">
                <span>재현율</span>
                <i style={{ width: p.recall + '%' }} className="r" />
                <b>{p.recall}%</b>
              </div>
              <div className="o-bar-row">
                <span>정밀도</span>
                <i style={{ width: p.precision + '%' }} className="p" />
                <b>{p.precision}%</b>
              </div>
            </div>
          ))}
        </div>
        <p className="o-note">
          재현율 46.9% → 36.9%: 시간이 지나며 놓치는 사기가 늘었습니다. v1 학습 때 정한 임계값 0.185도 이 기간엔 재현율
          58%밖에 안 됩니다.
        </p>
        <Source>docs/evaluation/seo-data-model.md §2, §3-3-1</Source>
      </section>
      <section className="o-card">
        <div className="o-hd">
          <h2>데이터 구간 (시간순)</h2>
          <Tag kind="example" />
        </div>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>구간</th>
                <th>일차</th>
                <th>건수</th>
                <th>사기율</th>
                <th>용도</th>
              </tr>
            </thead>
            <tbody>
              {split.map(r => (
                <tr key={r[0]}>
                  {r.map((c, i) => (
                    <td key={i}>{c}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Source>docs/evaluation/seo-data-model.md §1-2</Source>
      </section>
      <section className="o-card">
        <div className="o-hd">
          <h2>주간 분포 변화 · 라벨 전 지표 (v1 고정 백테스트)</h2>
          <Tag kind="example" title="고정 백테스트 · 운영 DB 아님" />
        </div>
        <p className="o-muted">
          기준 {driftBacktest.baselineDays[0]}~{driftBacktest.baselineDays[1]}일차(거래일){' '}
          {driftBacktest.baselineRows.toLocaleString('en-US')}건과 7일 단위로 비교 · 같은 v1 점수라 모델 교체 영향 없이
          기간 변화만 봅니다 · 경보 임계값 {driftBacktest.alertThreshold ?? '미설정'}
        </p>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>기간</th>
                <th>거래 수</th>
                <th>거래 금액 PSI</th>
                <th>v1 점수 PSI</th>
              </tr>
            </thead>
            <tbody>
              {driftBacktest.windows.map(w => (
                <tr key={w.days[0]}>
                  <td>
                    {w.days[0]}~{w.days[1]}일차
                  </td>
                  <td>{w.rows.toLocaleString('en-US')}</td>
                  <td>{w.amountPsi == null ? '제외 (3일 구간)' : w.amountPsi.toFixed(4)}</td>
                  <td>{w.scorePsi == null ? '제외 (3일 구간)' : w.scorePsi.toFixed(4)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="o-note">
          7일 구간 PSI가 모두 0.012 이하로, 이 기간 입력·점수 분포는 거의 그대로입니다. 그런데도 아래 재현율은 검증
          구간보다 낮습니다. 분포만 보면 놓치는 성능 저하가 있어서, 라벨이 확정된 뒤의 재현율을 따로 봅니다.
        </p>
        <Source>docs/evaluation/kyeongho-challenger-monitoring/drift-backtest.json (신경호, 487d1e4)</Source>
      </section>
      <section className="o-card">
        <div className="o-hd">
          <h2>주간 재현율 · 라벨 확정 후 지표 (v1 고정 백테스트)</h2>
          <Tag kind="example" title="IEEE-CIS 역사 라벨 · 운영 DB 아님" />
        </div>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>기간</th>
                <th>거래 수</th>
                <th>실제 사기</th>
                <th>71점 이상 재현율</th>
                <th>81점 이상 재현율</th>
              </tr>
            </thead>
            <tbody>
              {driftBacktest.windows
                .filter(w => w.recall81 != null)
                .map(w => (
                  <tr key={w.days[0]}>
                    <td>
                      {w.days[0]}~{w.days[1]}일차
                    </td>
                    <td>{w.rows.toLocaleString('en-US')}</td>
                    <td>{w.fraud?.toLocaleString('en-US')}</td>
                    <td>{w.recall71}%</td>
                    <td>{w.recall81}%</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        <Source>같은 파일 · 162~182일차 저장된 v1 점수와 역사 라벨 연결</Source>
      </section>
    </>
  );
}

/** 연결 점검: 화면별 API와 상태 / Connection check */
/* ───────── 시스템 상태 (연결 점검 개편) / System status ─────────
 * 이미 있는 API만 30초마다 불러 정상·주의·중단을 판정한다. 새 백엔드 API 없음.
 * Polls existing APIs every 30s; no new backend endpoints. */
export type CheckState = 'ok' | 'warn' | 'down' | 'idle';
export type Check = {
  key: string;
  name: string;
  desc: string;
  api: string;
  state: CheckState;
  value: string;
  ms: number | null;
  downSince: number | null;
};
export type SystemStatus = {
  checks: Check[];
  busy: boolean;
  checkedAt: number | null;
  recovered: string;
  run: () => Promise<void>;
};
const SLOW_MS = 2000;
const CHECK_DEFS: {
  key: string;
  name: string;
  desc: string;
  api: string;
  path: string;
  read: (j: unknown) => string;
}[] = [
  {
    key: 'server',
    name: '결제 서버',
    desc: 'FastAPI · 결제 받고 판정 돌려줌',
    api: 'GET /health',
    path: '/health',
    read: j => {
      if ((j as { status?: string } | null)?.status !== 'ok') throw new Error('Health check failed');
      return '응답 정상';
    },
  },
  {
    key: 'db',
    name: 'DB',
    desc: 'MySQL · 거래·알림·인증 기록',
    api: 'GET /health/ready',
    path: '/health/ready',
    read: () => '준비 완료',
  },
  {
    key: 'model',
    name: '위험 점수 모델',
    desc: 'LightGBM · 판정에 쓰는 모델',
    api: '최근 거래의 model_version',
    path: '/admin/transactions?limit=1',
    read: j => {
      const t = (j as Page<Transaction>).items[0];
      return t ? `${t.model_version || '버전 미확인'} · ${t.policy_version || '정책 미확인'}` : '아직 판정 없음';
    },
  },
  {
    key: 'login',
    name: '관리자 로그인',
    desc: '세션 · 60분 뒤 만료',
    api: 'GET /admin/me',
    path: '/admin/me',
    read: j => `${(j as { username?: string }).username || '관리자'} 로그인 중`,
  },
  {
    key: 'data',
    name: '거래 · 알림 조회',
    desc: '대시보드 · 거래 내역 · 알림',
    api: 'GET /admin/dashboard',
    path: '/admin/dashboard',
    read: j => {
      const d = j as { risk_detected_count?: number; unread_alert_count?: number };
      return `위험 감지 ${d.risk_detected_count ?? 0} · 미확인 알림 ${d.unread_alert_count ?? 0}`;
    },
  },
  {
    key: 'review',
    name: '재학습 검토 대상',
    desc: '처음 보는 값이 들어온 거래',
    api: 'GET /admin/transactions?review_only=true',
    path: '/admin/transactions?limit=25&review_only=true',
    read: j => `검토 대상 ${(j as Page<Transaction>).items.length}건 (미확정)`,
  },
];
const PENDING_DEFS: { key: string; name: string; desc: string; value: string }[] = [
  { key: 'mail', name: '이메일 발송', desc: 'SMTP · 발송 상태 조회 미연동', value: '발송 가능 여부 미확인' },
  { key: 'mlflow', name: 'MLflow', desc: '모델 기록 · @champion', value: '—' },
  { key: 'airflow', name: 'Airflow', desc: '재학습 · 감시 DAG 실행', value: '—' },
  { key: 'evidently', name: 'Evidently', desc: '드리프트 감시 결과', value: '—' },
];

/** 콘솔 전체에서 한 번만 돌리는 상태 검사 / Shared status polling for the console */
export function useSystemStatus(demo: boolean, api: Api): SystemStatus {
  const [checks, setChecks] = useState<Check[]>(() =>
    CHECK_DEFS.map(d => ({
      key: d.key,
      name: d.name,
      desc: d.desc,
      api: d.api,
      state: 'idle',
      value: '확인 중…',
      ms: null,
      downSince: null,
    })),
  );
  const [busy, setBusy] = useState(false),
    [checkedAt, setCheckedAt] = useState<number | null>(null),
    [recovered, setRecovered] = useState('');
  const prev = useRef<Check[]>([]);
  const run = useCallback(async () => {
    setBusy(true);
    const out = await Promise.all(
      CHECK_DEFS.map(async (d): Promise<Check> => {
        const base = { key: d.key, name: d.name, desc: d.desc, api: d.api };
        const old = prev.current.find(c => c.key === d.key);
        if (demo) return { ...base, state: 'idle', value: '샘플 모드 (서버 없음)', ms: null, downSince: null };
        const t0 = performance.now();
        try {
          const j = await api<unknown>(d.path);
          const ms = Math.round(performance.now() - t0);
          return { ...base, state: ms > SLOW_MS ? 'warn' : 'ok', value: d.read(j), ms, downSince: null };
        } catch (e) {
          const st = (e as { status?: number }).status;
          return {
            ...base,
            state: 'down',
            value: st
              ? `${st} 오류`
              : e instanceof Error && e.message === 'Health check failed'
                ? '정상 상태 미확인'
                : '응답 없음',
            ms: null,
            downSince: old?.downSince ?? Date.now(),
          };
        }
      }),
    );
    const back = out
      .filter(c => c.state === 'ok' && prev.current.find(o => o.key === c.key)?.state === 'down')
      .map(c => {
        const o = prev.current.find(x => x.key === c.key)!;
        return `${c.name} 복구됨 (중단 ${fmtDur(Date.now() - (o.downSince ?? Date.now()))})`;
      });
    setRecovered(back.join(' · '));
    prev.current = out;
    setChecks(out);
    setCheckedAt(Date.now());
    setBusy(false);
  }, [demo, api]);
  useEffect(() => {
    let stop = false,
      timer: ReturnType<typeof setTimeout>;
    const loop = async () => {
      await run();
      if (!stop) timer = setTimeout(loop, 30000);
    };
    void loop();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [run]);
  return { checks, busy, checkedAt, recovered, run };
}
function fmtDur(ms: number) {
  const s = Math.max(1, Math.round(ms / 1000));
  return s < 60 ? `${s}초` : `${Math.round(s / 60)}분`;
}
function fmtAgo(t: number | null) {
  if (!t) return '확인 전';
  const s = Math.round((Date.now() - t) / 1000);
  return s < 5 ? '방금 확인' : s < 60 ? `${s}초 전 확인` : `${Math.round(s / 60)}분 전 확인`;
}
const STATE_TEXT: Record<CheckState, string> = { ok: '● 정상', warn: '● 주의', down: '● 중단', idle: '○ 확인 전' };
function counts(checks: Check[]) {
  return {
    ok: checks.filter(c => c.state === 'ok').length,
    warn: checks.filter(c => c.state === 'warn').length,
    down: checks.filter(c => c.state === 'down').length,
  };
}

/** 모든 화면 맨 아래 뉴스줄 / Bottom ticker on every console screen */
export function StatusTicker({ status }: { status: SystemStatus }) {
  const c = counts(status.checks),
    bad = status.checks.filter(x => x.state === 'down' || x.state === 'warn');
  const items = status.checks.map(x => (
    <span key={x.key} className={'o-tk-i ' + x.state}>
      <b>{x.state === 'idle' ? '○' : '●'}</b>
      {x.name} {x.state === 'ok' ? '정상' : x.value}
      {x.ms != null && ` ${x.ms}ms`}
    </span>
  ));
  const tail = [
    <span key="p" className="o-tk-i idle">
      <b>○</b>MLflow · Airflow · Evidently · 메일 연결 전
    </span>,
    <span key="t" className="o-tk-i idle">
      {fmtAgo(status.checkedAt)} · 30초마다
    </span>,
  ];
  return (
    <div className={'o-ticker' + (bad.length ? ' alert' : '')} role="status" aria-live="polite">
      <div className="o-tk-lab">
        <b className={c.down ? 'down' : c.warn ? 'warn' : 'ok'}>●</b>정상 {c.ok}
        {c.warn > 0 && ` · 주의 ${c.warn}`}
        {c.down > 0 && ` · 중단 ${c.down}`} · 연결 전 {PENDING_DEFS.length}
      </div>
      <div className="o-tk-win">
        {bad.length ? (
          <div className="o-tk-fix">
            {bad.map(x => (
              <span key={x.key} className={'o-tk-i ' + x.state}>
                <b>●</b>
                {x.name} {x.value}
                {x.downSince && ` · ${fmtDur(Date.now() - x.downSince)}째`}
                {x.state === 'warn' && x.ms != null && ` · 응답 ${x.ms}ms (느림)`}
              </span>
            ))}
            <button className="o-tk-btn" disabled={status.busy} onClick={() => void status.run()}>
              다시 확인
            </button>
          </div>
        ) : status.recovered ? (
          <div className="o-tk-fix">
            <span className="o-tk-i ok">
              <b>●</b>
              {status.recovered}
            </span>
          </div>
        ) : (
          <div className="o-tk-run">
            {items}
            {tail}
            {items}
            {tail}
          </div>
        )}
      </div>
      <Link className="o-tk-go" to="/admin/connections">
        시스템 상태 <ArrowRight size={13} />
      </Link>
    </div>
  );
}

/** 시스템 상태 페이지 / System status page (기존 연결 점검 자리) */
export function ConnectionView({ status }: { status: SystemStatus }) {
  const [showApi, setShowApi] = useState(false);
  const c = counts(status.checks);
  const screens: [string, string, TagKind, string][] = [
    ['대시보드 숫자 카드', 'GET /admin/dashboard', 'live', ''],
    ['거래 내역 · 상세', 'GET /admin/transactions, /admin/transactions/{id}', 'live', ''],
    ['고위험 알림 · 읽음', 'GET /admin/alerts, POST /admin/alerts/{id}/read', 'live', ''],
    ['재학습 검토 대상', 'GET /admin/transactions?review_only=true', 'live', ''],
    [
      '모의 결제 · 이메일 인증',
      'POST /transactions, /email/send·verify·retry',
      'live',
      '결제 테스트 키는 개발 서버가 붙임',
    ],
    ['재학습 요청', 'GET · POST /admin/retraining/requests', 'live', '백엔드에 Airflow 연결 설정 필요'],
    ['모델 전환 · 복구 (담당자 기록)', '없음', 'backend', '전환·이력 API 필요 (담당자·사유·시각 저장)'],
    ['모델 성능 · 후보 비교', '없음', 'example', 'MLflow 조회 API 생기면 교체'],
    ['드리프트 감시', `GET ${DRIFT_PATH}`, 'live', '감시 DAG 실행 결과 필요'],
    ['비밀번호 변경', '없음', 'backend', 'E03 · 화면은 준비됨'],
  ];
  const dot = (k: string) => {
    const x = status.checks.find(y => y.key === k);
    return x ? x.state : 'idle';
  };
  const flow: [string, string][] = [
    ['결제 요청', 'server'],
    ['결제 서버 (FastAPI)', 'server'],
    ['위험 점수 (모델)', 'model'],
    ['DB (MySQL)', 'db'],
    ['관리자 화면', 'data'],
  ];
  return (
    <div className={showApi ? 'o-sys api-on' : 'o-sys'}>
      <div className="o-top">
        <div>
          <h1>시스템 상태</h1>
          <p className="o-sub">
            결제가 들어와서 판정·저장·관리자 화면까지 가는 각 단계가 정상인지 봅니다. 30초마다 새로 고칩니다 ·{' '}
            {fmtAgo(status.checkedAt)}.
          </p>
        </div>
        <div className="o-sys-tools">
          <span className="o-sys-cnt">
            <b className="ok">정상 {c.ok}</b>
            <b className="warn">주의 {c.warn}</b>
            <b className="down">중단 {c.down}</b>
            <b className="idle">연결 전 {PENDING_DEFS.length}</b>
          </span>
          <label className="o-switch">
            <input type="checkbox" checked={showApi} onChange={e => setShowApi(e.target.checked)} />
            <i />
            API 보기
          </label>
          <button className="secondary" disabled={status.busy} onClick={() => void status.run()}>
            <RefreshCw size={15} />
            다시 확인
          </button>
        </div>
      </div>
      <div className="o-flow">
        {flow.map(([n, k], i) => (
          <span key={n}>
            {i > 0 && <em>→</em>}
            <span className="o-flow-i">
              <b className={dot(k)} />
              {n}
            </span>
          </span>
        ))}
        <em>·</em>
        <span className="o-flow-i">
          <b className="idle" />
          MLflow · Airflow · Evidently <small>(연결 전)</small>
        </span>
      </div>
      <div className="o-cards">
        {status.checks.map(x => (
          <div key={x.key} className={'o-sc ' + x.state}>
            <div className="o-sc-hd">
              <b>{x.name}</b>
              <span className={'o-st ' + x.state}>{STATE_TEXT[x.state]}</span>
            </div>
            <small>{x.desc}</small>
            <strong>{x.value}</strong>
            <code className="o-api">{x.api}</code>
            <span className="o-meta">
              {x.ms != null ? `응답 ${x.ms}ms · ` : ''}
              {x.state === 'down' && x.downSince
                ? `${fmtDur(Date.now() - x.downSince)}째 중단`
                : fmtAgo(status.checkedAt)}
            </span>
          </div>
        ))}
        {PENDING_DEFS.map(x => (
          <div key={x.key} className="o-sc idle">
            <div className="o-sc-hd">
              <b>{x.name}</b>
              <span className="o-st idle">○ 연결 전</span>
            </div>
            <small>{x.desc}</small>
            <strong>{x.value}</strong>
            <code className="o-api">없음</code>
            <span className="o-meta">
              <Tag kind="backend" />
            </span>
          </div>
        ))}
      </div>
      <section className="o-card">
        <div className="o-hd">
          <h2>화면별 연결 상태</h2>
          <small>회의에서 "왜 안 돼요?"가 나오면 이 표를 보세요</small>
        </div>
        <div className="o-table">
          <table>
            <thead>
              <tr>
                <th>화면</th>
                <th className="o-apicol">API</th>
                <th>상태</th>
                <th>필요한 것</th>
              </tr>
            </thead>
            <tbody>
              {screens.map(s => (
                <tr key={s[0]}>
                  <td>{s[0]}</td>
                  <td className={'o-apicol ' + (s[1] === '없음' ? 'o-muted' : 'mono')}>{s[1]}</td>
                  <td>
                    <Tag kind={s[2]} />
                  </td>
                  <td className="o-muted">{s[3] || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
