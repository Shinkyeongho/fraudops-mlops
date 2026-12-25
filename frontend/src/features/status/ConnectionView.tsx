import { useState, type ReactNode } from 'react';
import { RefreshCw } from 'lucide-react';
import { CardHeader, PageTitle } from '../../shared/headings';
import { Tag, type TagKind } from '../../shared/tags';
import { DRIFT_PATH } from '../drift/driftReport';
import { PENDING, STATE_TEXT, counts, duration, timeAgo, type Check } from './checks';
import type { SystemStatus } from './useSystemStatus';

/** 화면마다 [화면, 쓰는 API, 연결 상태, 필요한 것] / Which API each screen uses */
const SCREENS: [string, string, TagKind, string][] = [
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
/** 결제가 지나가는 길과 그 단계를 확인하는 항목 / Payment path and the check behind each step */
const FLOW: [string, string][] = [
  ['결제 요청', 'server'],
  ['결제 서버 (FastAPI)', 'server'],
  ['위험 점수 (모델)', 'model'],
  ['DB (MySQL)', 'db'],
  ['관리자 화면', 'data'],
];

/** 시스템 상태 페이지 / System status page (기존 연결 점검 자리) */
export function ConnectionView({ status }: { status: SystemStatus }) {
  const [showApi, setShowApi] = useState(false);
  const c = counts(status.checks);
  const stateOf = (key: string) => status.checks.find(check => check.key === key)?.state ?? 'idle';
  return (
    <div className={showApi ? 'o-sys api-on' : 'o-sys'}>
      <PageTitle
        title="시스템 상태"
        subtitle={`결제가 들어와서 판정·저장·관리자 화면까지 가는 각 단계가 정상인지 봅니다. 30초마다 새로 고칩니다 · ${timeAgo(status.checkedAt)}.`}
      >
        <div className="o-sys-tools">
          <span className="o-sys-cnt">
            <b className="ok">정상 {c.ok}</b>
            <b className="warn">주의 {c.warn}</b>
            <b className="down">중단 {c.down}</b>
            <b className="idle">연결 전 {PENDING.length}</b>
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
      </PageTitle>
      <div className="o-flow">
        {FLOW.map(([n, k], i) => (
          <span key={n}>
            {i > 0 && <em>→</em>}
            <span className="o-flow-i">
              <b className={stateOf(k)} />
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
          <StatusCard key={x.key} check={x} stateText={STATE_TEXT[x.state]}>
            {x.ms != null ? `응답 ${x.ms}ms · ` : ''}
            {x.state === 'down' && x.downSince
              ? `${duration(Date.now() - x.downSince)}째 중단`
              : timeAgo(status.checkedAt)}
          </StatusCard>
        ))}
        {PENDING.map(x => (
          <StatusCard key={x.key} check={{ ...x, api: '없음', state: 'idle' }} stateText="○ 연결 전">
            <Tag kind="backend" />
          </StatusCard>
        ))}
      </div>
      <section className="o-card">
        <CardHeader title="화면별 연결 상태">
          <small>회의에서 "왜 안 돼요?"가 나오면 이 표를 보세요</small>
        </CardHeader>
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
              {SCREENS.map(s => (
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

function StatusCard({
  check: { name, desc, value, api, state },
  stateText,
  children,
}: {
  check: Pick<Check, 'name' | 'desc' | 'value' | 'api' | 'state'>;
  stateText: string;
  children: ReactNode;
}) {
  return (
    <div className={'o-sc ' + state}>
      <div className="o-sc-hd">
        <b>{name}</b>
        <span className={'o-st ' + state}>{stateText}</span>
      </div>
      <small>{desc}</small>
      <strong>{value}</strong>
      <code className="o-api">{api}</code>
      <span className="o-meta">{children}</span>
    </div>
  );
}
