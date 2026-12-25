import { useEffect, useRef, useState } from 'react';
import { later } from './backgroundTimer';
import { readFraudRows, readRows, send, type Row, type Sent } from './replayRows';

/** 남은 거래가 이보다 적으면 다음 100건을 미리 받는다 / Prefetch below this many remaining rows */
const PREFETCH = 20;
const LOG_SIZE = 8;

/** 원본 거래를 정해진 간격으로 하나씩 보내고 결과를 센다 / Sends rows one at a time and tallies the decisions */
export function useReplayFeed() {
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
    readRows(offset)
      .then(page => {
        setTotal(page.total);
        setFraudTotal(page.fraud);
        setRows(rs => [...rs, ...page.items]);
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
    readFraudRows(fraudTotal)
      .then(setPool)
      .catch(() => setMix(0));
  }, [mix, pool.length, fraudTotal]);
  // 남은 거래가 20건 아래로 내려가면 다음 100건을 미리 받아 둠 / prefetch the next page
  useEffect(() => {
    if (rows.length && rows.length < total && rows.length - next < PREFETCH) load(rows.length);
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
        const entry = await send(row, `replay-${run.current}-${inject ? `inj${sends}-` : ''}${row.source_id}`);
        if (entry.error) setOn(false);
        const key = entry.error ? 'ERROR' : entry.status!;
        setTally(t => ({
          ...t,
          [key]: (t[key] || 0) + 1,
          ...(row.label ? { FRAUD: (t.FRAUD || 0) + 1 } : {}),
          ...(entry.version === 'demo' ? { DEMO: 1 } : {}),
          ...(inject ? { INJ: (t.INJ || 0) + 1 } : {}),
        }));
        setLast(l => [entry, ...l].slice(0, LOG_SIZE));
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

  const left = total - next;
  const perMs =
    on && started.current && next > started.current[1] + 5
      ? (Date.now() - started.current[0]) / (next - started.current[1])
      : gap;
  return {
    total,
    fraudTotal,
    loadError,
    on,
    gap,
    next,
    tally,
    last,
    mix,
    setMix,
    left,
    /** 지금까지의 실제 속도로 계산한 남은 시간(분) / Minutes left at the measured pace */
    eta: Math.round((left * perMs) / 60000),
    toggle: () => {
      started.current = on ? null : [Date.now(), next];
      setOn(!on);
    },
    changeGap: (value: number) => {
      setGap(value);
      started.current = on ? [Date.now(), next] : null;
    },
  };
}
