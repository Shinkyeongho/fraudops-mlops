import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight } from 'lucide-react';
import type { Api } from '../../api/client';
import type { Alert, Page, Transaction } from '../../api/types';
import { Tag } from '../../shared/tags';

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
