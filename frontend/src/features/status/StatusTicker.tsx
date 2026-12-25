import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import { PENDING, counts, duration, timeAgo } from './checks';
import type { SystemStatus } from './useSystemStatus';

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
      {timeAgo(status.checkedAt)} · 30초마다
    </span>,
  ];
  return (
    <div className={'o-ticker' + (bad.length ? ' alert' : '')} role="status" aria-live="polite">
      <div className="o-tk-lab">
        <b className={c.down ? 'down' : c.warn ? 'warn' : 'ok'}>●</b>정상 {c.ok}
        {c.warn > 0 && ` · 주의 ${c.warn}`}
        {c.down > 0 && ` · 중단 ${c.down}`} · 연결 전 {PENDING.length}
      </div>
      <div className="o-tk-win">
        {bad.length ? (
          <div className="o-tk-fix">
            {bad.map(x => (
              <span key={x.key} className={'o-tk-i ' + x.state}>
                <b>●</b>
                {x.name} {x.value}
                {x.downSince && ` · ${duration(Date.now() - x.downSince)}째`}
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
