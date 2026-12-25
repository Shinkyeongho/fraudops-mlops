import type { Api } from '../../api/client';
import { clock } from '../../shared/format';
import { CardHeader } from '../../shared/headings';
import { Tag } from '../../shared/tags';
import { useDriftReport } from '../drift/driftReport';
import { timeAgo } from '../status/checks';
import type { SystemStatus } from '../status/useSystemStatus';
import { driftMetric } from './driftStage';
import { metricFor, stages, type Metric, type Stage } from './pipeline';
import { FEED, INTERVAL_SECONDS, SAMPLE_FEED, usePipelineFeed } from './pipelineFeed';

const NO_DATA: Omit<Metric, 'value'> = {
  kind: 'unknown',
  state: 'idle',
  tool: '—',
  note: '',
  source: '조회 전 또는 응답 없음',
};

/** ML 단계 상태 줄: 데이터 → 모델 → 기록 → 서빙 → 감시 → 재학습 → 배포 / ML pipeline status strip */
export function PipelineStrip({ status, demo, api }: { status: SystemStatus; demo: boolean; api: Api }) {
  const drift = driftMetric(useDriftReport(api, !demo));
  const { data, at, failed, reload } = usePipelineFeed(demo);
  const server = status.checks.find(check => check.key === 'server');
  const connected = server?.state === 'ok' || server?.state === 'warn';
  const serving: Metric = {
    tool: 'FastAPI',
    state: server?.state ?? 'idle',
    source: demo ? '샘플 모드에서 조회하지 않음' : (server?.api ?? '확인 전'),
    kind: demo ? 'example' : connected ? 'live' : 'unknown',
    value: demo ? '샘플 모드' : (server?.value ?? '확인 중'),
    note: demo ? '서버 조회 안 함' : (server?.ms != null ? server.ms + 'ms · ' : '') + timeAgo(status.checkedAt),
  };
  const cards = (Object.keys(stages) as Stage[]).map(id => {
    const item: Metric =
      id === 'serving'
        ? serving
        : id === 'monitor' && drift
          ? drift
          : data
            ? metricFor(id, data, !demo && FEED !== SAMPLE_FEED)
            : { ...NO_DATA, value: failed ? '조회 실패' : '확인 중' };
    return { ...item, id, name: stages[id] };
  });
  return (
    <section className="o-card o-pipe">
      <CardHeader title="모델 운영 단계">
        <small>
          {failed ? '자료 조회 실패 · 자동 재시도' : at ? '자료 조회 ' + clock(new Date(at)) : '자료 조회 중'} ·{' '}
          {INTERVAL_SECONDS}초 간격
          <button className="pipe-refresh" onClick={reload}>
            자료 갱신
          </button>
        </small>
      </CardHeader>
      <ol>
        {cards.map(s => (
          <li key={s.id} className={s.state}>
            <div className="o-pipe-top">
              <span className="o-dot" />
              <b>{s.name}</b>
              {s.kind === 'pending' || s.kind === 'unknown' ? (
                <Tag kind="backend">{s.kind === 'pending' ? '미연동' : '미확인'}</Tag>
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
