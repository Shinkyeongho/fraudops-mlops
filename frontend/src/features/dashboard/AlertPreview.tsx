import { Link } from 'react-router-dom';
import { Check, ChevronRight, RefreshCw } from 'lucide-react';
import type { Alert } from '../../api/types';
import { alertKind, labelOf, score } from '../../shared/decision';
import { dateTime } from '../../shared/format';
import { AlertIcon } from '../alerts/AlertIcon';

/** 확인하지 않은 알림 3건 미리 보기 / Up to three unread alerts */
export function AlertPreview({ alerts }: { alerts: Alert[] }) {
  const unread = alerts.filter(a => !a.read_at);
  return (
    <section className="panel risk-panel">
      <div className="panel-title">
        <div>
          <h2>
            <span className="dot red-dot" />
            고위험 알림
          </h2>
          <p>우선 확인이 필요한 차단 거래</p>
        </div>
        <Link to="/admin/alerts">
          전체 보기 <ChevronRight size={14} />
        </Link>
      </div>
      <div className="alert-preview">
        {unread.slice(0, 3).map(a => (
          <Link
            to={`/admin/transactions/${a.transaction_id}`}
            key={a.alert_id}
            className={`alert-${alertKind(a.reason).cls}`}
          >
            <span className="alert-symbol">
              <AlertIcon reason={a.reason} size={19} />
            </span>
            <div>
              <strong>
                {alertKind(a.reason).cls === 'otp' ? '이메일 인증 실패' : '고위험 거래 감지'}{' '}
                <span>#{a.transaction_id}</span>
              </strong>
              <p>
                {labelOf(a.reason)} · {dateTime(a.created_at)}
              </p>
            </div>
            <b>
              {score(a.risk_score)}
              <small>위험 점수</small>
            </b>
            <ChevronRight size={16} />
          </Link>
        ))}
        {!unread.length && (
          <div className="empty">
            <Check size={27} />
            <p>미확인 알림이 없습니다.</p>
          </div>
        )}
      </div>
      <div className="panel-foot">
        <RefreshCw size={14} />
        20초 간격 자동 조회 · 요청 완료 후 다음 갱신
      </div>
    </section>
  );
}
