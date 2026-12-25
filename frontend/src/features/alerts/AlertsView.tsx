import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, ChevronRight, RefreshCw, ShieldCheck } from 'lucide-react';
import type { Api } from '../../api/client';
import { mergeById } from '../../api/pages';
import { startPolling } from '../../api/polling';
import type { Alert, Page } from '../../api/types';
import { alertKind, labelOf, score } from '../../shared/decision';
import { dateTime } from '../../shared/format';
import { Heading } from '../../shared/headings';
import { Badge } from '../../shared/tags';
import { AlertIcon } from './AlertIcon';

/** 고위험 알림 목록과 읽음 처리 / High-risk alerts */
export function AlertsView({
  demo,
  api,
  alerts,
  read,
  refresh,
}: {
  demo: boolean;
  api: Api;
  alerts: Alert[];
  read: (id: number) => Promise<void>;
  refresh: () => Promise<void>;
}) {
  const [unread, setUnread] = useState(true),
    [items, setItems] = useState<Alert[]>([]),
    [next, setNext] = useState<number | null>(null),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false);
  const load = useCallback(
    async (before?: number) => {
      if (demo) return;
      setBusy(true);
      setError('');
      try {
        const page = await api<Page<Alert>>(
          `/admin/alerts?unread_only=${unread}&limit=25${before ? `&before_id=${before}` : ''}`,
        );
        setItems(old => (before ? mergeById(old, page.items, a => a.alert_id) : page.items));
        setNext(page.next_before_id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [demo, api, unread],
  );
  useEffect(() => startPolling(() => load(), 20000), [load, alerts]);
  const list = (demo ? alerts : items).filter(a => !unread || !a.read_at);
  return (
    <>
      <Heading
        title="고위험 알림"
        subtitle="81점 즉시 차단과 이메일 인증 실패로 차단된 거래를 검토하고 읽음 상태를 관리하세요."
      >
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            void load();
            void refresh();
          }}
        >
          <RefreshCw size={15} />
          새로고침
        </button>
      </Heading>
      <div className="tabs">
        <button className={unread ? 'active' : ''} onClick={() => setUnread(true)}>
          미확인
        </button>
        <button className={!unread ? 'active' : ''} onClick={() => setUnread(false)}>
          전체 알림
        </button>
        <small>20초 자동 갱신 · Asia/Seoul</small>
      </div>
      {error && <div className="error">{error}</div>}
      <section className="panel">
        {busy && !list.length ? (
          <div className="empty">알림 불러오는 중…</div>
        ) : (
          list.map(a => (
            <div className={`alert-row alert-${alertKind(a.reason).cls}`} key={a.alert_id}>
              <div className="alert-symbol">
                <AlertIcon reason={a.reason} size={22} />
              </div>
              <div className="alert-body">
                <Link to={`/admin/transactions/${a.transaction_id}`}>
                  <strong>거래 #{a.transaction_id}</strong>{' '}
                  <span className="alert-kind">{alertKind(a.reason).text}</span> <ChevronRight size={14} />
                </Link>
                <p>
                  {labelOf(a.reason)} · 위험 점수 {score(a.risk_score)}
                </p>
                <small>
                  발생 {dateTime(a.created_at)} · 읽음 {dateTime(a.read_at)}
                </small>
              </div>
              <Badge status={a.status} />
              <button
                className="secondary"
                disabled={busy || !!a.read_at}
                onClick={async () => {
                  setBusy(true);
                  try {
                    await read(a.alert_id);
                    await load();
                  } catch (e) {
                    setError((e as Error).message);
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                <Check size={15} />
                {a.read_at ? '읽음' : '읽음 처리'}
              </button>
            </div>
          ))
        )}
        {!busy && !list.length && (
          <div className="empty">
            <ShieldCheck size={32} />
            <p>확인할 알림이 없습니다.</p>
          </div>
        )}
      </section>
      {next !== null && !demo && (
        <button className="secondary load-more" disabled={busy} onClick={() => load(next)}>
          다음 알림 불러오기
        </button>
      )}
    </>
  );
}
