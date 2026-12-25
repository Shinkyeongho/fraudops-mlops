/**
 * 과거 거래 재생 → 결제 API 보내기 / Send replayed IEEE-CIS rows to the payment API
 * - 개발 서버의 /replay-rows(replayRows.ts)가 원본 CSV에서 131~161일차 86,636건을 시간순으로 100건씩 잘라 줌
 * - 그 거래를 정해진 간격마다 POST /pay/transactions 로 보냄
 * - 결제 키는 vite 프록시가 서버 쪽에서 붙임. 브라우저에는 키가 없음.
 * - 서버가 점수·판정을 매기고 DB에 저장하므로 대시보드·알림이 20초 갱신 때 같이 움직임
 * - 정답(isFraud)은 보내지 않음. "정답 대조"를 켰을 때만 화면 표에 보여 줌
 */
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Pause, Play, Send } from 'lucide-react';

type Row = {
  source_id: number;
  day: number;
  amount: number;
  label: number;
  features: Record<string, unknown>;
  inj?: boolean;
};
type Sent = { row: Row; id?: number; status?: string; score?: number | null; version?: string; error?: string };
const PAGE = 100;
// 이 탭이 뒤로 가도(대시보드 탭을 보고 있어도) 보내기가 멈추지 않게 Worker 안의 타이머를 씀
// Browsers throttle timers in background tabs; a worker timer keeps the feed going while the dashboard tab is in front
let worker: Worker | null = null,
  seq = 0;
const waits = new Map<number, () => void>();
function later(fn: () => void, ms: number) {
  if (!worker) {
    worker = new Worker(
      URL.createObjectURL(
        new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data[0]),e.data[1])'], { type: 'text/javascript' }),
      ),
    );
    worker.onmessage = e => {
      const f = waits.get(e.data);
      waits.delete(e.data);
      f?.();
    };
  }
  const id = ++seq;
  waits.set(id, fn);
  worker.postMessage([id, ms]);
  return () => {
    waits.delete(id);
  };
}
const GAPS: [number, string][] = [
  [1000, '1초마다 1건'],
  [500, '0.5초마다 1건'],
  [200, '0.2초마다 1건'],
  [100, '0.1초마다 1건'],
];
const STATUS: Record<string, [string, string]> = {
  PROCEED: ['진행', 'ok'],
  AUTH_REQUIRED: ['추가 인증', 'auth'],
  BLOCKED: ['차단', 'blk'],
  HELD: ['보류', 'held'],
};

export function ReplayFeed({ labels }: { labels: boolean }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [total, setTotal] = useState(0);
  const [fraudTotal, setFraudTotal] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [on, setOn] = useState(false);
  const [gap, setGap] = useState(1000);
  const [next, setNext] = useState(0);
  const [tally, setTally] = useState<Record<string, number>>({});
  const [last, setLast] = useState<Sent[]>([]);
  // 시연용 사기 섞기: 같은 기간 실제 사기 거래를 N건마다 1건 끼워 넣음 / demo fraud injection from real fraud rows
  const [mix, setMix] = useState(0);
  const [sends, setSends] = useState(0);
  const [pool, setPool] = useState<Row[]>([]);
  const loading = useRef(false);
  const started = useRef<[number, number] | null>(null); // [시작 시각, 시작 때 보낸 수] / for a measured ETA
  const run = useRef(Date.now().toString(36));

  const load = (offset: number) => {
    if (loading.current) return;
    loading.current = true;
    fetch(`/replay-rows?offset=${offset}&limit=${PAGE}`)
      .then(async r => {
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || '원본 거래를 못 읽었습니다.');
        return d;
      })
      .then(d => {
        setTotal(d.total);
        setFraudTotal(d.fraud);
        setRows(rs => [...rs, ...d.items]);
      })
      .catch(e => {
        setLoadError(e.message);
        setOn(false);
      })
      .finally(() => {
        loading.current = false;
      });
  };
  useEffect(() => {
    load(0);
  }, []);
  useEffect(() => {
    if (!mix || pool.length || !fraudTotal) return;
    fetch(`/replay-rows?only=fraud&offset=${Math.floor(Math.random() * Math.max(1, fraudTotal - 300))}&limit=200`)
      .then(r => r.json())
      .then(d => setPool((d.items as Row[]).map(x => ({ ...x, inj: true }))))
      .catch(() => setMix(0));
  }, [mix, pool.length, fraudTotal]);
  // 남은 거래가 20건 아래로 내려가면 다음 100건을 미리 받아 둠 / prefetch the next page
  useEffect(() => {
    if (rows.length && rows.length < total && rows.length - next < 20) load(rows.length);
  }, [next, rows.length, total]);

  useEffect(() => {
    if (!on) return;
    if (total && next >= total) {
      setOn(false);
      return;
    }
    const inject = mix > 0 && pool.length > 0 && sends % mix === mix - 1;
    if (!inject && next >= rows.length) return;
    const row = inject ? pool[Math.floor(sends / mix) % pool.length] : rows[next];
    const cancel = later(
      async () => {
        let entry: Sent = { row };
        try {
          const r = await fetch('/pay/transactions', {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'Idempotency-Key': `replay-${run.current}-${inject ? `inj${sends}-` : ''}${row.source_id}`,
            },
            body: JSON.stringify({ amount: row.amount, currency: 'USD', features: row.features }),
          });
          const body = await r.json().catch(() => ({}));
          if (!r.ok) throw new Error(`${r.status} ${typeof body.detail === 'string' ? body.detail : '결제 API 오류'}`);
          entry = {
            row,
            id: body.transaction_id,
            status: body.status,
            score: body.risk_score,
            version: body.model_version,
          };
        } catch (e) {
          entry = { row, error: (e as Error).message };
          setOn(false);
        }
        const key = entry.error ? 'ERROR' : entry.status!;
        setTally(t => ({
          ...t,
          [key]: (t[key] || 0) + 1,
          ...(row.label ? { FRAUD: (t.FRAUD || 0) + 1 } : {}),
          ...(entry.version === 'demo' ? { DEMO: 1 } : {}),
          ...(inject ? { INJ: (t.INJ || 0) + 1 } : {}),
        }));
        setLast(l => [entry, ...l].slice(0, 8));
        setSends(n => n + 1);
        if (!inject) {
          setNext(n => n + 1);
          setRows(rs => {
            rs[next] = undefined as unknown as Row;
            return rs;
          });
        }
      },
      sends === 0 ? 0 : gap,
    );
    return cancel;
  }, [on, next, rows, gap, total, mix, pool, sends]);

  const sentOk = Object.entries(tally)
    .filter(([k]) => STATUS[k])
    .reduce((a, [, v]) => a + v, 0);
  const count = (k: string) => tally[k] || 0;
  const mock = !!tally.DEMO;
  const left = total - next;
  const perMs =
    on && started.current && next > started.current[1] + 5
      ? (Date.now() - started.current[0]) / (next - started.current[1])
      : gap;
  const eta = Math.round((left * perMs) / 60000);

  return (
    <section className="o-card rp-feed">
      <div className="rp-feed-hd">
        <div>
          <h2>
            <Send size={16} /> 결제 API로 보내기
          </h2>
          <p>
            원본 거래를 {gap / 1000}초마다 1건씩 결제 서버에 보냅니다. 서버가 점수를 매겨 DB에 저장하면 대시보드와
            알림이 20초 안에 따라 움직입니다. 보내는 동안 이 탭은 닫지 마세요 (다른 탭을 보고 있어도 계속 보냅니다).
          </p>
        </div>
        <div className="rp-feed-ctl">
          <select
            aria-label="보내는 간격"
            value={gap}
            onChange={e => {
              setGap(+e.target.value);
              started.current = on ? [Date.now(), next] : null;
            }}
          >
            {GAPS.map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
          <button
            className="rp-play"
            disabled={!total || next >= total}
            onClick={() => {
              started.current = on ? null : [Date.now(), next];
              setOn(!on);
            }}
          >
            {on ? <Pause size={15} /> : <Play size={15} />}
            {on ? '멈춤' : next ? '이어서 보내기' : '보내기 시작'}
          </button>
          <select aria-label="시연용 사기 섞기" value={mix} onChange={e => setMix(+e.target.value)}>
            <option value={0}>사기 섞기 끔 (원본 그대로)</option>
            <option value={20}>20건마다 실제 사기 1건</option>
            <option value={10}>10건마다 실제 사기 1건</option>
            <option value={5}>5건마다 실제 사기 1건</option>
          </select>
          <a href="/admin" target="_blank" rel="noreferrer">
            대시보드 새 창으로 →
          </a>
        </div>
      </div>
      {loadError && <p className="rp-feed-err">{loadError}</p>}
      <div className="rp-feed-stats">
        <span>
          보냄 <b>{sentOk.toLocaleString()}</b> / {total.toLocaleString()}
        </span>
        {Object.entries(STATUS).map(([k, [t, c]]) => (
          <span key={k} className={c}>
            {t} <b>{count(k).toLocaleString()}</b>
          </span>
        ))}
        {count('INJ') > 0 && (
          <span className="auth">
            섞어 넣은 사기 <b>{count('INJ')}</b>
          </span>
        )}
        {count('ERROR') > 0 && (
          <span className="blk">
            실패 <b>{count('ERROR')}</b>
          </span>
        )}
        {labels && (
          <span>
            보낸 것 중 실제 사기 <b>{count('FRAUD')}</b> / 전체 {fraudTotal.toLocaleString()}
          </span>
        )}
        {total > 0 && (
          <span className="rp-feed-eta">
            남은 {left.toLocaleString()}건 · 이 속도로 약{' '}
            {eta >= 60 ? `${Math.floor(eta / 60)}시간 ${eta % 60}분` : `${eta}분`}
          </span>
        )}
      </div>
      {mock && (
        <p className="rp-feed-warn">
          연결된 서버가 모의 점수(금액 = 점수)로 판정하고 있습니다. 화면 연동 확인용이며 모델 성능으로 해석하면 안
          됩니다. 실제 모델이 붙은 서버에서 다시 보내 주세요.
        </p>
      )}
      {last.length > 0 && (
        <div className="rp-feed-log">
          <table>
            <thead>
              <tr>
                <th>원본 ID</th>
                <th>일차</th>
                <th>금액</th>
                <th>서버 거래</th>
                <th>점수</th>
                <th>판정</th>
                {labels && <th>원본 정답</th>}
              </tr>
            </thead>
            <tbody>
              {last.map((s, i) => (
                <tr key={`${s.row.source_id}-${i}`}>
                  <td>
                    {s.row.source_id}
                    {s.row.inj && <span className="rp-inj">섞음</span>}
                  </td>
                  <td>{s.row.day}</td>
                  <td>${s.row.amount.toFixed(2)}</td>
                  <td>{s.id ? <Link to={`/admin/transactions/${s.id}`}>#{s.id}</Link> : '—'}</td>
                  <td>{s.score == null ? '—' : Math.round(Number(s.score))}</td>
                  <td>
                    {s.error ? (
                      <span className="blk">{s.error}</span>
                    ) : (
                      <span className={STATUS[s.status!]?.[1]}>{STATUS[s.status!]?.[0] || s.status}</span>
                    )}
                  </td>
                  {labels && <td>{s.row.label ? <span className="blk">사기</span> : '정상'}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="rp-feed-note">
        IEEE-CIS 원본 131~161일차 {total ? total.toLocaleString() : '86,636'}건(사기{' '}
        {fraudTotal ? fraudTotal.toLocaleString() : '…'}건)을 빠짐없이 시간순으로 보냅니다. 원본 CSV는 각자 PC의
        ieee-fraud-detection 폴더에서 개발 서버가 100건씩 잘라 읽습니다. 정답은 서버로 보내지 않습니다. 보낸 거래는
        연결된 서버 DB에 실제로 저장됩니다. "사기 섞기"를 켜면 같은 기간의 실제 사기 거래를 N건마다 1건 더 끼워
        넣습니다. 시연에서 잡아내는 장면을 보여 주기 위한 것이라 이때의 사기 비율·성능은 실제 운영 수치로 쓰면 안
        됩니다.
      </p>
    </section>
  );
}
