import { useEffect, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';
import hours from '../../data/replayHours.json';
import { count, dollars } from '../../shared/format';
import { ReplayFeed } from './ReplayFeed';

/** 금액은 0.001달러 단위 정수로 모아 둔다 / Amounts are stored as integer mills */
const fromMills = (mills: number) => dollars(mills / 1000);
const share = (part: number, total: number) => (total ? ((part * 100) / total).toFixed(2) + '%' : '—');
const stamp = (i: number) => `${131 + Math.floor(i / 24)}일차 ${String(i % 24).padStart(2, '0')}시`;
const cumulative = [[0, 0, 0, 0]];
hours.forEach((row, i) => cumulative.push(row.map((v, j) => v + cumulative[i][j])));
const peak = Math.max(...hours.map(row => row[0]));

/** 거래 재생: 시간별 집계를 흘려보내고, 원하면 결제 API로도 보낸다 / Replay hourly totals, optionally sending rows */
export function Replay() {
  const [end, seek] = useState(24);
  const [playing, play] = useState(true);
  const [repeat, loop] = useState(true);
  const [speed, setSpeed] = useState(3);
  const [labels, reveal] = useState(true);
  useEffect(() => {
    if (!playing) return;
    if (end === hours.length && !repeat) {
      play(false);
      return;
    }
    const timer = setTimeout(() => seek(end === hours.length ? 1 : Math.min(hours.length, end + speed)), 1000);
    return () => clearTimeout(timer);
  }, [playing, end, speed, repeat]);
  const [transactions, amount, fraud, fraudAmount] = cumulative[end];
  const recent = hours.slice(Math.max(0, end - 24), end);
  const stats = [
    ['누적 거래', count(transactions) + '건', '전체 86,636건'],
    ['누적 거래 금액', fromMills(amount), 'USD · 달러 단위 반올림'],
    [
      '사기 거래',
      labels ? count(fraud) + '건' : '미확정',
      labels ? '전체의 ' + share(fraud, transactions) : '라벨 공개 전',
    ],
    [
      '사기 거래 금액',
      labels ? fromMills(fraudAmount) : '미확정',
      labels ? '거래 금액의 ' + share(fraudAmount, amount) : '라벨 공개 전',
    ],
  ];
  function jump(to: number) {
    play(false);
    seek(to);
  }
  return (
    <main className="rp">
      <header>
        <span />
        <strong>
          <i className="rp-live" />
          실시간 재생 스트림 · IEEE-CIS 원본 거래를 시간순으로 흘려보냄
        </strong>
      </header>
      <div className="rp-title">
        <div>
          <small>IEEE-CIS　/　131–161일차</small>
          <h1>거래 재생</h1>
        </div>
        <div className="rp-switch">
          {['라벨 공개 전', '정답 대조'].map((s, i) => (
            <button key={s} aria-pressed={labels === !!i} onClick={() => reveal(!!i)}>
              {s}
            </button>
          ))}
        </div>
      </div>
      <section className="o-card rp-player">
        <div className="rp-controls">
          <button
            className="rp-play"
            onClick={() => {
              if (!playing && end === hours.length) seek(1);
              play(!playing);
            }}
          >
            {playing ? <Pause size={16} /> : <Play size={16} />}
            {playing ? '일시정지' : '재생'}
          </button>
          <button onClick={() => jump(1)}>
            <RotateCcw size={15} />
            처음
          </button>
          <button onClick={() => jump(hours.length)}>전체 보기</button>
          <select aria-label="재생 속도" value={speed} onChange={e => setSpeed(+e.target.value)}>
            {[1, 3, 6, 24].map(v => (
              <option value={v} key={v}>
                초당 {v}시간
              </option>
            ))}
          </select>
          <label>
            <input type="checkbox" checked={repeat} onChange={e => loop(e.target.checked)} />
            반복
          </label>
          <b>
            {stamp(end - 1)} · {end} / {hours.length}시간
          </b>
        </div>
        <input
          type="range"
          aria-label="재생 위치"
          aria-valuetext={stamp(end - 1)}
          value={end}
          min={1}
          max={hours.length}
          onChange={e => jump(+e.target.value)}
        />
        <p>
          원본 거래를 시간별로 집계했습니다.{' '}
          {labels
            ? '사기 여부는 원본 정답(isFraud) 기준이며 사기 금액은 실제 손실액과 다릅니다.'
            : '거래 당시 확인할 수 있는 금액과 건수만 표시합니다.'}{' '}
          반복 시 누적값은 초기화됩니다.
        </p>
      </section>
      <ReplayFeed labels={labels} />
      <div className="rp-stats">
        {stats.map(([label, value, hint]) => (
          <section key={label} className="o-card">
            {label}
            <strong>{value}</strong>
            <small>{hint}</small>
          </section>
        ))}
      </div>
      <div className="rp-grid">
        <section className="o-card">
          <h2>
            시간별 거래량 <small>최근 24시간</small>
          </h2>
          <div className="rp-bars">
            {recent.map(([total, , bad], i) => {
              const time = stamp(end - recent.length + i);
              const info = time + ' · ' + total + '건' + (labels ? ' · 사기 ' + bad + '건' : '');
              return (
                <button key={time} title={info} aria-label={info} onClick={() => jump(end - recent.length + i + 1)}>
                  <i style={{ height: share(total, peak) }}>
                    {labels && bad > 0 && <em style={{ height: share(bad, total) }} />}
                  </i>
                </button>
              );
            })}
          </div>
          <div className="rp-axis">
            <small>{stamp(end - recent.length)}</small>
            <small>{stamp(end - 1)}</small>
          </div>
          <p>
            <b>■</b> 전체 거래 {labels && <span>　■ 그중 사기 거래</span>}　막대를 누르면 해당 시각에 멈춥니다.
          </p>
        </section>
        <section className="o-card">
          <h2>최근 거래 집계</h2>
          <table>
            <thead>
              <tr>
                <th>시각</th>
                <th>거래</th>
                <th>금액</th>
                {labels && <th>사기</th>}
              </tr>
            </thead>
            <tbody>
              {recent
                .slice(-6)
                .reverse()
                .map(([total, sum, bad], i) => (
                  <tr key={end - i}>
                    <td>{stamp(end - i - 1)}</td>
                    <td>{count(total)}</td>
                    <td>{fromMills(sum)}</td>
                    {labels && <td>{bad}</td>}
                  </tr>
                ))}
            </tbody>
          </table>
        </section>
      </div>
      <p>
        출처 · IEEE-CIS train_transaction.csv 기준 상대 시간입니다. 위 시간별 집계는 결제 요청 없이 원본만 재생합니다.
        “결제 API로 보내기”를 켠 거래만 서버에 저장됩니다.
      </p>
    </main>
  );
}
