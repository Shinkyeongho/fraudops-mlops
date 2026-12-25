import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  ArrowRight,
  Bell,
  Database,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  SlidersHorizontal,
} from 'lucide-react';
import type { Api } from '../../api/client';
import type { Alert, Transaction } from '../../api/types';
import { SAMPLE_POLICY_VERSION } from '../../data/samples';
import { dateTime } from '../../shared/format';
import { Heading } from '../../shared/headings';
import { TransactionTable } from '../transactions/TransactionTable';
import { AlertPreview } from './AlertPreview';
import { StatusDistribution } from './StatusDistribution';
import { useDashboard } from './useDashboard';

/** 최근 거래 표에 보여 줄 건수 / Rows in the recent table */
const RECENT = 5;
const CARDS = [
  {
    label: '위험 탐지',
    field: 'risk_detected_count',
    icon: Activity,
    color: 'blue',
    caption: '위험 신호 · 추가 인증 · 고위험 차단',
  },
  {
    label: '고위험 차단',
    field: 'high_risk_blocked_count',
    icon: ShieldAlert,
    color: 'red',
    caption: '81점 이상 즉시 차단만 (이메일 인증 실패 제외)',
  },
  {
    label: '확정 사기',
    field: 'confirmed_fraud_count',
    icon: ShieldCheck,
    color: 'purple',
    caption: '사후 확정 기준 · 모델 판정과 구분',
  },
  {
    label: '미확인 알림',
    field: 'unread_alert_count',
    icon: Bell,
    color: 'orange',
    caption: '이전 날짜 포함 · 이메일 인증 실패 차단 포함',
  },
] as const;

/** 운영 대시보드. top에는 다른 기능의 요약 카드를 끼워 넣는다 / Dashboard; `top` receives summary cards from other features */
export function DashboardView(p: {
  demo: boolean;
  api: Api;
  samples: Transaction[];
  alerts: Alert[];
  refreshAlerts: () => Promise<void>;
  top?: ReactNode;
}) {
  const dashboard = useDashboard(p.api, p.demo);
  const { day, latest, live, busy, updated, error, setError } = dashboard;
  const reload = () => {
    dashboard.reload();
    void p.refreshAlerts().catch(e => setError(e.message));
  };
  const stats = p.demo
    ? {
        risk_detected_count: p.samples.filter(t => t.reason !== 'LOW_RISK' && t.status !== 'HELD').length,
        high_risk_blocked_count: p.samples.filter(t => t.reason === 'HIGH_RISK').length,
        confirmed_fraud_count: 0,
        unread_alert_count: p.alerts.filter(a => !a.read_at).length,
      }
    : dashboard.summary;
  return (
    <>
      <Heading
        title="운영 대시보드"
        subtitle={
          p.demo
            ? '샘플 데이터'
            : live
              ? '새 거래 들어오는 중 · 5초마다 갱신'
              : '선택일 집계 · 최근 거래는 날짜와 무관하게 최신 5건 · 20초마다 자동 갱신 (새 거래가 들어오면 5초)'
        }
      >
        <Link to="/replay" className="secondary">
          과거 거래 재생
        </Link>
        <input aria-label="조회 날짜" type="date" value={day} onChange={e => dashboard.pickDay(e.target.value)} />
        <button className="secondary" disabled={busy} onClick={reload}>
          <RefreshCw size={15} className={busy ? 'spin' : ''} />
          새로고침
        </button>
      </Heading>
      {p.top}
      {p.demo && <p className="fine sample-date">샘플 집계는 날짜 필터와 무관한 화면 예시입니다.</p>}
      {error && <div className="error">{error}</div>}
      <div className="stats">
        {CARDS.map(c => (
          <div className="stat" key={c.field}>
            <div>
              <span>{c.label}</span>
              <span className={'stat-icon ' + c.color}>
                <c.icon size={19} />
              </span>
            </div>
            <strong>
              {stats ? stats[c.field].toLocaleString() : busy ? '…' : '—'}
              <small>건</small>
            </strong>
            <p>{c.caption}</p>
          </div>
        ))}
      </div>
      <div className="dashboard-grid">
        <StatusDistribution items={p.demo ? p.samples : latest} demo={p.demo} busy={busy} />
        <AlertPreview alerts={p.alerts} />
      </div>
      <section className="panel recent">
        <div className="panel-title">
          <div>
            <h2>최근 거래</h2>
            <p>거래별 위험 점수와 최신 대응 상태를 확인하세요.</p>
          </div>
          <Link to="/admin/transactions">
            모든 거래 <ArrowRight size={15} />
          </Link>
        </div>
        {p.demo ? (
          <TransactionTable items={p.samples.slice(0, RECENT)} />
        ) : busy && !latest.length ? (
          <div className="empty">거래 조회 중…</div>
        ) : (
          <TransactionTable items={latest.slice(0, RECENT)} />
        )}
      </section>
      <div className="bottom-strip">
        <div>
          <Database size={18} />
          <span>
            모델 버전 <b>{p.demo ? '미확인 (샘플)' : '거래별 응답 참조'}</b>
          </span>
        </div>
        <div>
          <SlidersHorizontal size={18} />
          <span>
            정책 버전 <b>{p.demo ? `${SAMPLE_POLICY_VERSION} (샘플)` : '거래별 응답 참조'}</b>
          </span>
        </div>
        {!p.demo && <small>마지막 성공 {dateTime(updated)}</small>}
      </div>
    </>
  );
}
