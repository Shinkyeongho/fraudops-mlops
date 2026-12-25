import { useCallback, useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import type { Api } from '../../api/client';
import { mergeById } from '../../api/pages';
import type { Page, Transaction } from '../../api/types';
import { clock } from '../../shared/format';
import { Heading } from '../../shared/headings';
import { TransactionTable, type ReviewSelection } from './TransactionTable';

const PAGE_SIZE = 25;
const REFRESH_MS = 20000;
const listPath = (review: boolean, before?: number) =>
  `/admin/transactions?limit=${PAGE_SIZE}${before ? `&before_id=${before}` : ''}${review ? '&review_only=true' : ''}`;

/** 거래 내역. reviewMode면 재학습 검토 대상만 보여 준다 / Transaction list; reviewMode shows retraining candidates */
export function Transactions({
  demo,
  api,
  samples,
  reviewMode = false,
  selection,
}: {
  demo: boolean;
  api: Api;
  samples: Transaction[];
  reviewMode?: boolean;
  selection?: ReviewSelection;
}) {
  const [items, setItems] = useState<Transaction[]>([]),
    [next, setNext] = useState<number | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [review, setReview] = useState(reviewMode);
  const load = useCallback(
    async (before?: number) => {
      setBusy(true);
      setError('');
      if (!before) setItems([]);
      try {
        const page = await api<Page<Transaction>>(listPath(review, before));
        setItems(old => (before ? mergeById(old, page.items, t => t.transaction_id) : page.items));
        setNext(page.next_before_id);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        setBusy(false);
      }
    },
    [api, review],
  );
  useEffect(() => {
    if (!demo) void load();
  }, [demo, load]);
  // 20초마다 첫 페이지만 조용히 다시 읽음. '더 보기'로 이전 거래를 펼쳤으면 읽던 자리를 지키려고 멈춤
  // Quietly refresh page 1 every 20 s; paused once older pages are loaded so the list doesn't jump
  const [polled, setPolled] = useState<Date | null>(null);
  useEffect(() => {
    if (demo || items.length > PAGE_SIZE) return;
    const t = setInterval(async () => {
      try {
        const page = await api<Page<Transaction>>(listPath(review));
        setItems(page.items);
        setNext(page.next_before_id);
        setPolled(new Date());
      } catch {
        /* 다음 주기에 다시 시도 */
      }
    }, REFRESH_MS);
    return () => clearInterval(t);
  }, [demo, api, review, items.length]);
  const refreshText = demo
    ? ''
    : items.length > PAGE_SIZE
      ? ' · 이전 거래를 펼쳐서 자동 갱신 멈춤'
      : ` · 20초마다 자동 갱신${polled ? ` (마지막 ${clock(polled)})` : ''}`;
  const subtitle =
    (reviewMode
      ? '처음 보는 값이 들어온 거래를 확인하고 재학습 대상으로 고릅니다.'
      : '서버의 최신 거래 판정과 인증 상태를 확인하세요.') + refreshText;
  return (
    <>
      <Heading title={reviewMode ? '재학습 검토' : '거래 내역'} subtitle={subtitle}>
        <button className="secondary" disabled={busy} onClick={() => (demo ? undefined : load())}>
          <RefreshCw size={15} />
          새로고침
        </button>
      </Heading>
      {!demo && !reviewMode && (
        <div className="tabs">
          <button className={!review ? 'active' : ''} onClick={() => setReview(false)}>
            전체 거래
          </button>
          <button className={review ? 'active' : ''} onClick={() => setReview(true)}>
            새 패턴 검토 대상
          </button>
          <small>{review ? '처음 보는 값이 들어온 거래 · 결제 판정과 별도' : ''}</small>
        </div>
      )}
      {error && (
        <div className="error">
          {error}
          <button onClick={() => load()}>재시도</button>
        </div>
      )}
      {busy && !items.length ? (
        <div className="empty">거래 불러오는 중…</div>
      ) : (
        <div className="panel">
          <TransactionTable items={demo ? samples : items} review={review && !demo} selection={selection} />
        </div>
      )}
      {next !== null && !demo && (
        <button className="secondary load-more" disabled={busy} onClick={() => load(next)}>
          다음 거래 불러오기
        </button>
      )}
    </>
  );
}
