import { useEffect, useState, type ReactNode } from 'react';
import { Link, useLocation, useParams } from 'react-router-dom';
import { Check, ShieldCheck } from 'lucide-react';
import type { Api } from '../../api/client';
import type { Alert, Transaction } from '../../api/types';
import { sampleSources } from '../../data/samples';
import { labelOf, score } from '../../shared/decision';
import { dateTime } from '../../shared/format';
import { Heading } from '../../shared/headings';
import { Pairs } from '../../shared/tables';
import { Badge } from '../../shared/tags';
import { labelText, reviewReason } from './review';

export function TransactionDetail({
  demo,
  api,
  samples,
  alerts,
  read,
}: {
  demo: boolean;
  api: Api;
  samples: Transaction[];
  alerts: Alert[];
  read: (id: number) => Promise<void>;
}) {
  const fromReview = (useLocation().state as { from?: string } | null)?.from === 'review';
  const { id } = useParams();
  const [t, setT] = useState<Transaction | null>(null),
    [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setT(null);
    setError('');
    if (demo) {
      const found = samples.find(t => String(t.transaction_id) === id);
      setT(found || null);
      if (!found) setError('거래를 찾을 수 없습니다.');
    } else
      api<Transaction>(`/admin/transactions/${id}?include_review=true`)
        .then(t => {
          if (active) setT(t);
        })
        .catch(e => {
          if (active) setError(e.message);
        });
    return () => {
      active = false;
    };
  }, [id, demo, api, samples]);
  return (
    <>
      <Link className="text-link" to={fromReview ? '/admin/review' : '/admin/transactions'}>
        {fromReview ? '← 재학습 검토' : '← 거래 목록'}
      </Link>
      <Heading title={`거래 #${id}`} subtitle="최신 거래 판정과 최근 인증 정보를 확인하세요." />
      {error && <div className="error">{error}</div>}
      {t ? (
        <div className="detail-grid">
          <section className="panel detail">
            <div className="panel-title">
              <h2>거래 판정</h2>
              <Badge status={t.status} />
            </div>
            <div className="big-score">
              {score(t.risk_score)}
              <small>{t.risk_score !== null && '/ 100'}</small>
            </div>
            <Pairs items={decisionFacts(t, demo)} />
          </section>
          <section className="panel detail">
            <div className="panel-title">
              <h2>최근 인증</h2>
              <ShieldCheck size={19} />
            </div>
            {t.authentication ? (
              <Pairs
                items={[
                  ['인증 방식', t.authentication.method],
                  ['인증 상태', t.authentication.status],
                  ['시도 번호', t.authentication.attempt],
                  ['만료 시각', dateTime(t.authentication.expires_at)],
                ]}
              />
            ) : (
              <div className="empty">이 거래에는 인증 정보가 없습니다.</div>
            )}
            <div className="notice">전체 판정·인증 이력은 API 제공 후 연결됩니다.</div>
          </section>
          {!demo && (
            <section className="panel detail">
              <div className="panel-title">
                <h2>새 패턴 검토</h2>
                <span className="subtle-tag">결제 판정과 별도</span>
              </div>
              <Pairs
                items={[
                  ['검토 이유', (t.review_reasons || []).map(reviewReason).join(', ') || '검토 대상 아님'],
                  ['확정 여부', labelText(t)],
                  ['감지 시각', dateTime(t.review_detected_at ?? null)],
                  ['검토 모델 버전', t.review_model_version ?? '—'],
                  ['확정 시각', dateTime(t.labeled_at ?? null)],
                ]}
              />
            </section>
          )}
          <LinkedAlerts
            alerts={alerts.filter(a => a.transaction_id === t.transaction_id)}
            read={read}
            onError={setError}
          />
        </div>
      ) : (
        !error && <div className="empty">거래 조회 중…</div>
      )}
    </>
  );
}

function decisionFacts(t: Transaction, demo: boolean): [string, ReactNode][] {
  const sample = demo && sampleSources[t.transaction_id];
  return [
    ['거래 ID', `#${t.transaction_id}`],
    ['판정 사유', `${labelOf(t.reason)} (${t.reason})`],
    ['모델 버전', t.model_version ?? '버전 미확인'],
    ['정책 버전', t.policy_version ?? '버전 미확인'],
    ['금액 · 생성 시각', '현재 관리자 API에서 미제공'],
    ...(sample ? [['샘플 출처', 'ml/serving/examples/' + sample] as [string, ReactNode]] : []),
  ];
}

/** 이 거래에 달린 알림과 읽음 처리 / Alerts linked to this transaction */
function LinkedAlerts({
  alerts,
  read,
  onError,
}: {
  alerts: Alert[];
  read: (id: number) => Promise<void>;
  onError: (message: string) => void;
}) {
  const [busy, setBusy] = useState(false);
  return (
    <section className="panel detail">
      <h2>연결된 알림</h2>
      {alerts.map(a => (
        <div className="linked-alert" key={a.alert_id}>
          <p>
            알림 #{a.alert_id} · 읽음 {dateTime(a.read_at)}
          </p>
          <button
            className="secondary"
            disabled={busy || !!a.read_at}
            onClick={async () => {
              setBusy(true);
              try {
                await read(a.alert_id);
              } catch (e) {
                onError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            <Check size={15} />
            {a.read_at ? '읽음 완료' : '읽음 처리'}
          </button>
        </div>
      ))}
      {!alerts.length && <p className="muted">현재 조회된 연결 알림이 없습니다.</p>}
    </section>
  );
}
